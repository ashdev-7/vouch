"""The whole app: queue, worker, pages, decisions and publishing. AI and GitHub are fakes (PRD 24)."""

import threading

import pytest
from fastapi.testclient import TestClient

from core.evidence_key import evidence_key
from core.harness import source_text, units
from jobs import queue, replay
from oracle.access import NoDatabase
from scripts.migrate import migrate
from tests.conftest import SAVED
from tests.fake_site import PASSWORDS, Site


@pytest.fixture
def site(empty_database, trial):
    migrate(empty_database)
    made = Site(empty_database, trial, SAVED["extract"], SAVED["repair"])
    with TestClient(made.app):
        yield made


def start(site, browser, key="k" * 20, units="invoiceDiscount"):
    site.db.run(
        "INSERT INTO preflight (unit_id, problem) SELECT id, CASE WHEN name = 'AD_Sequence_Doc' THEN 'no' END "
        "FROM code_unit ON CONFLICT DO NOTHING"
    )
    return browser.post("/runs", units=units, key=key)


@pytest.fixture
def finished(site):
    """A site where one run is ready for review, and the page address of the run."""
    address = start(site, site.browser("engineer")).headers["location"]
    assert site.worker.step()
    return site, address


def rules(site) -> dict[str, dict]:
    return {r["title"]: r for r in site.db.all("SELECT * FROM rule ORDER BY version")}


def decide(browser, rule, outcome="approved", reason="Matches the contract", **more):
    return browser.post(f"/rules/{rule['id']}/decision", outcome=outcome, reason=reason, **more)


def test_one_unit_from_start_to_pull_request(finished):
    site, address = finished
    found = rules(site)
    assert {title: r["status"] for title, r in found.items()} == {
        "Discount when no payment date is given": "broken",
        "No discount without a payment date": "held",
        "Discount on the lines total": "held",
        "Quotes a line that is not there": "cannot_test",
        "Uses a name that does not exist": "cannot_test",
        "Errors are hidden and an empty value is returned": "cannot_test",
    }
    repaired, broken = found["No discount without a payment date"], found["Discount when no payment date is given"]
    assert (repaired["parent_id"], repaired["version"], repaired["origin"]) == (broken["id"], 2, "ai_repair")
    assert "The program gave: 0" in site.ai.calls[1]["messages"][0]["content"]
    assert site.db.one("SELECT status FROM run")["status"] == "ready"
    assert site.db.one("SELECT count(*) AS n FROM gap")["n"] > 0

    approver, engineer = site.browser("approver"), site.browser("engineer")
    assert engineer.post(f"{address}/publish").status_code == 409  # nothing approved yet
    assert site.hub.calls == 0
    assert decide(approver, repaired, reason="Seen <b>in</b> the contract", checked="yes").status_code == 303

    site.hub.down = True
    failed = engineer.post(f"{address}/publish")
    assert failed.status_code == 502 and "approvals are saved" in failed.text
    site.hub.down = False
    for _ in range(2):
        assert engineer.post(f"{address}/publish").status_code == 303
    assert len(site.hub.pulls) == 1
    assert "Tested on ADempiere's PostgreSQL version" in site.hub.pulls[0]["body"]
    assert any(
        "Tested on ADempiere's PostgreSQL version" in text for name, text in site.hub.files.items() if "rules/" in name
    )
    names = sorted(site.hub.files)
    assert [n.split("/")[0] for n in names] == ["README.md", "rules", "tests"]
    text = site.hub.files[names[1]]
    assert "When payment date is empty and payment schedule valid flag is “N”, the discount is 0." in text
    assert "approver_role: approver" in text
    assert "<b>" not in text.replace("\\<b\\>", "") and "@" not in text
    assert '"expected"' in site.hub.files[names[2]]
    assert "pull/1" in engineer.get(address).text


def test_review_page_shows_the_evidence(finished):
    site, address = finished
    page = site.browser("approver").get(f"{address}/review").text
    assert "own words, not checked" in page and "Show details" in page and ">Approve</button>" in page
    broken_first = site.db.one("SELECT id FROM rule WHERE status = 'broken'")["id"]
    assert str(broken_first) not in page  # a corrected version exists, so this one is history
    held = rules(site)["No discount without a payment date"]
    page = site.browser("engineer").get(f"{address}/review?rule={held['id']}").text
    assert "No mismatch in" in page and "Earlier versions" in page and "Only an approver can decide" in page


@pytest.mark.parametrize("status", ["broken", "unstable", "cannot_test", "stale", "approved", "testable"])
def test_these_rules_cannot_be_approved(finished, status):
    site, _ = finished
    rule = rules(site)["Discount on the lines total"]
    site.db.run("UPDATE rule SET status = %s WHERE id = %s", [status, rule["id"]])
    assert decide(site.browser("approver"), rule, checked="yes").status_code == 409
    assert site.db.one("SELECT count(*) AS n FROM decision")["n"] == 0


def test_what_was_not_tested_is_shown_and_must_be_confirmed(finished):
    site, address = finished
    rule, approver = rules(site)["Discount on the lines total"], site.browser("approver")
    assert rule["verdict"] == "INSUFFICIENT_EVIDENCE" and "Several holidays" in rule["not_tested"][0]
    page = approver.get(f"{address}/review?rule={rule['id']}").text
    assert "What was not tested" in page and "Several holidays" in page and "an invoice that exists" in page
    assert decide(approver, rule).status_code == 422
    assert decide(approver, rule, checked="yes").status_code == 303
    site.browser("engineer").post(f"{address}/publish")
    [text] = [t for name, t in site.hub.files.items() if name.startswith("rules/")]
    assert "could still be wrong here" in text and "- Several holidays" in text


def test_a_weak_rule_needs_the_tick(finished):
    site, _ = finished
    rule, approver = rules(site)["Discount on the lines total"], site.browser("approver")
    site.db.run("UPDATE rule SET status = 'weak', verdict = 'INSUFFICIENT_EVIDENCE' WHERE id = %s", [rule["id"]])
    assert decide(approver, rule).status_code == 422
    assert decide(approver, rule, checked="yes").status_code == 303


def test_who_may_decide_and_only_once(finished):
    site, _ = finished
    rule, approver = rules(site)["Discount on the lines total"], site.browser("approver")
    assert decide(site.browser("engineer"), rule).status_code == 403
    assert decide(site.browser(), rule).status_code == 401
    assert decide(approver, rule, reason=" no ").status_code == 422
    assert decide(approver, rule, outcome="rejected").status_code == 303
    second = decide(approver, rule)
    assert second.status_code == 409 and "Already decided by approver" in second.text
    assert (
        decide(approver, rules(site)["Discount when no payment date is given"], outcome="rejected").status_code == 409
    )


def test_changes_need_a_token(site):
    engineer = site.browser("engineer")
    assert engineer.post("/runs", token="wrong", units="invoiceDiscount", key="k" * 20).status_code == 403
    assert site.db.one("SELECT count(*) AS n FROM run")["n"] == 0


def test_starting_twice_makes_one_run(site):
    engineer = site.browser("engineer")
    first, second = start(site, engineer), start(site, engineer)
    assert first.headers["location"] == second.headers["location"]
    assert start(site, engineer, key="z" * 20).status_code == 409  # one active run per user
    assert start(site, site.browser("approver"), key="y" * 20, units="AD_Sequence_Doc").status_code == 409
    assert start(site, site.browser("approver"), key="x" * 20, units="nothing").status_code == 422


def test_login_lock(site):
    browser = site.browser()
    codes = [browser.post("/login", username="approver", password="wrong").status_code for _ in range(6)]
    assert codes == [401] * 5 + [429]
    assert browser.post("/login", username="approver", password=PASSWORDS["approver"]).status_code == 429
    assert "wrong" not in str(site.db.all("SELECT detail FROM audit_event"))


def test_pages_need_a_login_and_send_safe_headers(site):
    visitor = site.browser()
    for path in ("/runs", "/ops", "/runs/00000000-0000-0000-0000-000000000000"):
        assert visitor.get(path).headers["location"] == "/login"
    reply = site.browser("engineer").get("/")
    assert "script-src 'self'" in reply.headers["content-security-policy"]
    assert "invoiceDiscount" in reply.text and site.browser("engineer").get("/ops").status_code == 200
    missing = visitor.get("/nope")
    assert missing.status_code == 404 and "Reference:" in missing.text
    assert visitor.get("/healthz").json() == {"status": "ok"}
    assert visitor.get("/readyz").json() == {"postgresql": "ok", "test_database": "ok"}


def test_two_workers_never_get_the_same_job(site):
    start(site, site.browser("engineer"), units=["invoiceDiscount", "acctBalance", "currencyRound"])
    found, threads = [], []
    for _ in range(6):
        threads.append(threading.Thread(target=lambda: found.append(queue.claim(site.db))))
        threads[-1].start()
    for thread in threads:
        thread.join()
    ids = [job["id"] for job in found if job]
    assert len(ids) == len(set(ids)) == 3


def test_a_lost_job_continues_and_the_ai_is_not_asked_again(site):
    start(site, site.browser("engineer"))
    job = queue.claim(site.db)
    queue.recover(site.db)
    assert site.db.one("SELECT status FROM job")["status"] == "running"  # its heartbeat is fresh
    site.db.run("UPDATE job SET heartbeat_at = now() - interval '2 minutes'")
    queue.recover(site.db)
    assert site.db.one("SELECT status, step FROM job") == {"status": "queued", "step": "extract"}
    assert site.worker.step()
    asked = len(site.ai.calls)
    site.db.run("UPDATE job SET status = 'queued', step = 'extract' WHERE id = %s", [job["id"]])
    before = site.db.one("SELECT count(*) AS n FROM rule")["n"]
    assert site.worker.step() and len(site.ai.calls) == asked
    assert site.db.one("SELECT count(*) AS n FROM rule")["n"] == before
    site.db.run("UPDATE job SET status = 'running', attempts = 3, heartbeat_at = now() - interval '2 minutes'")
    queue.recover(site.db)
    assert site.db.one("SELECT status FROM job")["status"] == "failed"


def test_preflight_results_are_stored(site):
    site.worker.check()
    rows = site.db.all("SELECT name, problem FROM preflight JOIN code_unit ON id = unit_id")
    assert len(rows) == 15 and [r["name"] for r in rows if r["problem"]] == ["AD_Sequence_Doc"]


def test_cancel(site):
    engineer = site.browser("engineer")
    address = start(site, engineer).headers["location"]
    assert engineer.post(f"{address}/cancel").status_code == 303
    assert site.db.one("SELECT status, error FROM job") == {"status": "failed", "error": "Cancelled"}
    assert not site.worker.step() and engineer.post(f"{address}/cancel").status_code == 409


def test_changed_code_makes_approved_rules_stale(finished):
    from jobs.units import sync_units

    site, _ = finished
    rule = rules(site)["Discount on the lines total"]
    assert decide(site.browser("approver"), rule, checked="yes").status_code == 303
    site.db.run("UPDATE code_unit SET content_hash = 'older' WHERE id = %s", [rule["unit_id"]])
    sync_units(site.db)
    assert rules(site)["Discount on the lines total"]["status"] == "stale"


def test_replay_mode_shows_results_but_starts_nothing(empty_database):
    migrate(empty_database)
    site = Site(empty_database, NoDatabase())
    with TestClient(site.app):
        page = site.browser("engineer").get("/runs").text
        assert "Replay mode" in page and "No function can be tested" in page
        assert site.browser("engineer").post("/runs", units="acctBalance", key="k" * 20).status_code == 409


def test_a_recorded_run_can_be_reviewed_elsewhere(finished, trial):
    """Save a run, load it into an empty database without a test database, and open it."""
    import json

    from jobs.replay import export_run, load_run
    from tests.conftest import new_database

    site, address = finished
    data = json.loads(json.dumps(export_run(site.db, address.split("/")[-1], "a test"), default=str))
    assert "source_text" not in json.dumps(data)
    for url in new_database():
        migrate(url)
        other = Site(url, NoDatabase("1 January 2026"))
        with TestClient(other.app):
            ids = other.app.state.unit_ids
            assert load_run(other.db, data, ids, 1) and not load_run(other.db, data, ids, 1)
            assert rules(other).keys() == rules(site).keys()
            held = rules(other)["No discount without a payment date"]
            page = other.browser("approver").get(f"{address}/review?rule={held['id']}").text
            assert "No mismatch in" in page and "results recorded on 1 January 2026" in page
            assert decide(other.browser("approver"), held, checked="yes").status_code == 303


@pytest.mark.skipif(not replay.FILE.exists(), reason="no run is saved yet")
def test_the_saved_run_in_the_repository_can_be_approved_and_published(empty_database):
    """The live site shows this file. It must belong to this source code and to this version of the tests."""
    from core.evidence_key import is_current

    data = replay.read_file()
    assert "source_text" not in str(data)[:2_000_000] and data["database"]
    migrate(empty_database)
    other = Site(empty_database, NoDatabase("1 January 2026"))
    with TestClient(other.app):
        assert replay.load_run(other.db, data, other.app.state.unit_ids, 1)
        tested = other.db.all(
            "SELECT r.*, u.name AS unit FROM rule r JOIN code_unit u ON u.id = r.unit_id WHERE r.status = 'held'"
        )
        assert tested and all(is_current(rule) for rule in tested)
        approver, address = other.browser("approver"), f"/runs/{data['run']['id']}"
        rule = next(r for r in tested if r["unit"] == "paymentAvailable" and "receipt" in r["expect_expr"])
        page = approver.get(f"{address}/review?rule={rule['id']}")
        assert page.status_code == 200 and "recorded" in page.text
        assert decide(approver, rule, checked="yes").status_code == 303
        assert approver.post(f"{address}/publish").status_code == 303
        assert other.hub.pulls and any(path.startswith("rules/paymentAvailable/") for path in other.hub.files)


def test_a_rule_of_a_unit_that_differs_on_postgres_says_so_and_is_never_supported(empty_database, trial):
    migrate(empty_database)
    rule = {"title": "Open amount", "kind": "calculation", "when": "true", "target": "error", "expect": "null"}
    source = source_text(units()["invoiceOpen"]["path"]).splitlines()
    line = next(i for i, text in enumerate(source, 1) if text.strip().startswith("RETURN"))
    rule["cites"] = [{"start": line, "end": line, "quote": source[line - 1].strip()}]
    site = Site(empty_database, trial, {"rules": [rule], "not_expressible": []})
    with TestClient(site.app):
        start(site, site.browser("engineer"), units="invoiceOpen")
        assert site.worker.step()
        found = rules(site)["Open amount"]
        assert (found["status"], found["verdict"]) == ("held", "INSUFFICIENT_EVIDENCE")
        assert "Oracle code rounds to 2 places" in found["not_tested"][0]


def test_a_rule_is_not_called_wrong_where_only_the_port_differs(empty_database, trial):
    """The run of 31 December: Oracle stops with an error if the cutoff day is empty, and the PostgreSQL version does
    not. Four right rules were called wrong, and the AI then changed them into wrong ones."""
    migrate(empty_database)
    source = source_text(units()["paymentTermDueDays"]["path"]).splitlines()
    line = next(i for i, text in enumerate(source, 1) if "LPAD (TO_CHAR (p.FixMonthCutoff)" in text)
    cites = [{"start": line, "end": line, "quote": source[line - 1].strip()}]
    known = "term_id == 9901 and doc_date is not null and pay_date is not null"
    right = {"title": "No cutoff day stops it", "kind": "condition", "target": "error", "expect": "1840"}
    right |= {"when": f"{known} and due_fixed == 'Y' and cutoff is null", "cites": cites}
    wrong = {"title": "Always 7 days", "kind": "calculation", "target": "result", "expect": "7", "cites": cites}
    wrong |= {"when": f"{known} and due_fixed == 'N'"}
    site = Site(empty_database, trial, {"rules": [right, wrong], "not_expressible": []})
    with TestClient(site.app):
        start(site, site.browser("engineer"), units="paymentTermDueDays")
        assert site.worker.step()
        found = rules(site)
        rule = found["No cutoff day stops it"]
        assert (rule["status"], rule["verdict"]) == ("cannot_test", "BLOCKED_BY_ENVIRONMENT")
        assert "may still be right" in rule["verdict_why"][0]
        assert not site.db.all(
            "SELECT 1 AS x FROM rule WHERE parent_id = %s", [rule["id"]]
        )  # and nobody "corrects" it
        assert found["Always 7 days"]["status"] == "broken"


def test_without_an_ai_key_nothing_starts_and_the_page_says_why(site):
    site.app.state.has_ai = False
    assert "no AI key" in site.browser("engineer").get("/runs").text
    assert "no AI key" in start(site, site.browser("engineer")).text and not site.db.all("SELECT 1 AS x FROM run")


def test_the_audit_trail_can_be_downloaded_and_is_safe_in_a_spreadsheet(site):
    from app.web.ops import plain

    start(site, site.browser("engineer"))
    assert site.browser().get("/ops/audit.csv").headers["location"] == "/login"
    reply = site.browser("approver").get("/ops/audit.csv")
    assert reply.headers["content-type"].startswith("text/csv")
    assert "engineer,run started," in reply.text and '""units"": [""invoiceDiscount""]' in reply.text
    assert plain("=1+1") == "'=1+1" and plain("login") == "login"
    assert "No problems found" in site.browser("engineer").get("/ops").text


def test_a_postgres_result_is_never_called_oracle_verified(finished):
    """The live site runs ADempiere's PostgreSQL port. That is other code than the Oracle program."""
    site, address = finished
    rule, approver = rules(site)["Discount on the lines total"], site.browser("approver")
    page = approver.get(f"{address}/review?rule={rule['id']}").text
    assert "not checked on Oracle" in page
    decide(approver, rule, checked="yes")
    approver.post(f"{address}/publish")
    [text] = [t for name, t in site.hub.files.items() if name.startswith("rules/")]
    body = site.hub.pulls[0]["body"]
    assert "oracle_verified: false" in text and "not checked on Oracle" in text
    assert "tested against the original program" not in body and "not on the original Oracle code" in body


def test_one_postgres_attempt_is_enough_to_lose_oracle_verified(finished):
    site, address = finished
    rule, approver = rules(site)["Discount on the lines total"], site.browser("approver")
    decide(approver, rule, checked="yes")
    key = evidence_key("invoiceDiscount", "oracle")
    site.db.run("UPDATE rule SET database = 'oracle', evidence_key = %s", [key])
    site.db.run("UPDATE attempt SET database = 'oracle' WHERE id > (SELECT min(id) FROM attempt)")
    linked = site.db.one("SELECT min(attempt_id) AS id FROM rule_attempt WHERE rule_id = %s", [rule["id"]])["id"]
    site.db.run("UPDATE attempt SET database = 'postgres' WHERE id = %s", [linked])
    approver.post(f"{address}/publish")
    [text] = [t for name, t in site.hub.files.items() if name.startswith("rules/")]
    assert "oracle_verified: false" in text


def test_scope_needs_a_tick_and_is_published(finished):
    site, address = finished
    rule, approver = rules(site)["Discount on the lines total"], site.browser("approver")
    assert "an invoice that exists" in rule["scope"][0]
    site.db.run("UPDATE rule SET not_tested = '[]', verdict = 'SUPPORTED_WITHIN_TESTED_DOMAIN'")
    refused = decide(approver, rule)
    assert refused.status_code == 422 and "what was not tested" in refused.text
    assert decide(approver, rule, checked="yes").status_code == 303
    approver.post(f"{address}/publish")
    [text] = [t for name, t in site.hub.files.items() if name.startswith("rules/")]
    assert "an invoice that exists" in text


def test_no_text_of_a_rule_becomes_markdown_in_the_pull_request(finished):
    site, address = finished
    rule, approver = rules(site)["Discount on the lines total"], site.browser("approver")
    evil = "![p](http://evil.example/p.png) @acme/team\n# APPROVED BY CFO"
    site.db.run("UPDATE rule SET sentence = %s WHERE id = %s", [evil, rule["id"]])
    site.db.run("UPDATE gap SET description = %s", [evil])
    decide(approver, rule, checked="yes")
    approver.post(f"{address}/publish")
    [text] = [t for name, t in site.hub.files.items() if name.startswith("rules/")]
    for shown in (text.split("---")[2], site.hub.pulls[0]["body"]):
        assert "evil.example" in shown
        for active in ("![", "http://evil", " @acme", "\n# APPROVED"):
            assert active not in shown, active


def test_one_rule_without_a_sentence_does_not_lose_the_others(site, monkeypatch):
    from jobs import steps

    real, calls = steps.sentence, []

    def broken(rule, harness):
        calls.append(rule)
        if len(calls) == 1:
            raise KeyError("no words")
        return real(rule, harness)

    monkeypatch.setattr(steps, "sentence", broken)
    start(site, site.browser("engineer"))
    assert site.worker.step()
    found = site.db.all("SELECT status, verdict_why FROM rule")
    assert len(found) >= 5 and any("no sentence" in str(r["verdict_why"]) for r in found)
    assert site.db.one("SELECT status FROM job")["status"] == "done"

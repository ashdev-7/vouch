"""The whole app: queue, worker, pages, decisions and publishing. AI and GitHub are fakes (PRD 24)."""

import re
import threading

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from github.api import GitHub
from jobs import queue
from oracle.access import NoOracle
from scripts.migrate import migrate
from tests.conftest import SAVED, FakeAi

PASSWORDS = {"engineer": "engineer-pass-1", "approver": "approver-pass-1"}


class FakeGitHub:
    """Remembers one repository. `down` makes every call fail."""

    def __init__(self):
        self.pulls, self.files, self.down, self.calls = [], {}, False, 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        import json

        self.calls += 1
        if self.down:
            return httpx.Response(503)
        path, body = request.url.path.removeprefix("/repos/me/rules"), json.loads(request.content or "null")
        if path == "/pulls" and request.method == "GET":
            return httpx.Response(200, json=self.pulls)
        if path == "/pulls":
            self.pulls.append({"html_url": "https://github.com/me/rules/pull/1", "body": body["body"]})
            return httpx.Response(201, json=self.pulls[-1])
        if path == "/git/trees":
            self.files = {e["path"]: e["content"] for e in body["tree"]}
        answers = {"": {"default_branch": "main"}, "/git/ref/heads/main": {"object": {"sha": "p"}}}
        return httpx.Response(200, json=answers.get(path, {"sha": "s", "tree": {"sha": "t"}}))


class Site:
    def __init__(self, url, sandboxes, *answers):
        settings = Settings(
            "dev", "s" * 40, url, engineer_password=PASSWORDS["engineer"], approver_password=PASSWORDS["approver"]
        )
        self.hub, self.ai = FakeGitHub(), FakeAi(*answers)
        hub = GitHub("t", "me/rules", httpx.MockTransport(self.hub), sleep=lambda _: None)
        self.app = create_app(settings, sandboxes, self.ai, hub, work=False)

    @property
    def db(self):
        return self.app.state.db

    @property
    def worker(self):
        return self.app.state.worker

    def browser(self, user: str | None = None) -> "Browser":
        browser = Browser(self.app)
        if user:
            assert browser.post("/login", username=user, password=PASSWORDS[user]).status_code == 303
        return browser


class Browser:
    def __init__(self, app):
        self.http = TestClient(app, follow_redirects=False, raise_server_exceptions=False)

    def get(self, path):
        return self.http.get(path)

    def post(self, path, token=None, **form):
        if token is None:
            page = self.http.get("/login")
            page = self.http.get("/") if page.status_code == 303 else page
            token = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        return self.http.post(path, data=form | {"csrf_token": token})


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
    assert decide(approver, repaired, reason="Seen <b>in</b> the contract").status_code == 303

    site.hub.down = True
    failed = engineer.post(f"{address}/publish")
    assert failed.status_code == 502 and "approvals are saved" in failed.text
    site.hub.down = False
    for _ in range(2):
        assert engineer.post(f"{address}/publish").status_code == 303
    assert len(site.hub.pulls) == 1
    names = sorted(site.hub.files)
    assert [n.split("/")[0] for n in names] == ["README.md", "rules", "tests"]
    text = site.hub.files[names[1]]
    assert "When payment date is empty, the discount is 0." in text and "approver_role: approver" in text
    assert "<b>" not in text.replace("\\<b\\>", "") and "@" not in text
    assert '"expected"' in site.hub.files[names[2]]
    assert "pull/1" in engineer.get(address).text


def test_review_page_shows_the_evidence(finished):
    site, address = finished
    page = site.browser("approver").get(f"{address}/review").text
    assert "own words, not checked" in page and "Show details" in page and "Approve" in page
    broken_first = site.db.one("SELECT id FROM rule WHERE status = 'broken'")["id"]
    assert str(broken_first) not in page  # a corrected version exists, so this one is history
    held = rules(site)["No discount without a payment date"]
    page = site.browser("engineer").get(f"{address}/review?rule={held['id']}").text
    assert "No break found in" in page and "Earlier versions" in page and "Only an approver can decide" in page


@pytest.mark.parametrize("status", ["broken", "unstable", "cannot_test", "stale", "approved", "testable"])
def test_these_rules_cannot_be_approved(finished, status):
    site, _ = finished
    rule = rules(site)["Discount on the lines total"]
    site.db.run("UPDATE rule SET status = %s WHERE id = %s", [status, rule["id"]])
    assert decide(site.browser("approver"), rule, checked="yes").status_code == 409
    assert site.db.one("SELECT count(*) AS n FROM decision")["n"] == 0


def test_low_confidence_needs_the_tick(finished):
    site, _ = finished
    rule, approver = rules(site)["Discount on the lines total"], site.browser("approver")
    site.db.run("UPDATE rule SET status = 'weak', confidence = 'low' WHERE id = %s", [rule["id"]])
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
    for path in ("/", "/ops", "/runs/00000000-0000-0000-0000-000000000000"):
        assert visitor.get(path).headers["location"] == "/login"
    reply = site.browser("engineer").get("/")
    assert "script-src 'self'" in reply.headers["content-security-policy"]
    assert "invoiceDiscount" in reply.text and site.browser("engineer").get("/ops").status_code == 200
    missing = visitor.get("/nope")
    assert missing.status_code == 404 and "Reference:" in missing.text
    assert visitor.get("/healthz").json() == {"status": "ok"}
    assert visitor.get("/readyz").json() == {"postgresql": "ok", "oracle": "ok"}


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
    decide(site.browser("approver"), rule)
    site.db.run("UPDATE code_unit SET content_hash = 'older' WHERE id = %s", [rule["unit_id"]])
    sync_units(site.db)
    assert rules(site)["Discount on the lines total"]["status"] == "stale"


def test_replay_mode_shows_results_but_starts_nothing(empty_database):
    migrate(empty_database)
    site = Site(empty_database, NoOracle())
    with TestClient(site.app):
        page = site.browser("engineer").get("/").text
        assert "Replay mode" in page and "No unit can be tested" in page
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
        other = Site(url, NoOracle("1 January 2026"))
        with TestClient(other.app):
            ids = other.app.state.unit_ids
            assert load_run(other.db, data, ids, 1) and not load_run(other.db, data, ids, 1)
            assert rules(other).keys() == rules(site).keys()
            held = rules(other)["No discount without a payment date"]
            page = other.browser("approver").get(f"{address}/review?rule={held['id']}").text
            assert "No break found in" in page and "results recorded on 1 January 2026" in page
            assert decide(other.browser("approver"), held).status_code == 303

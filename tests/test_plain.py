"""The pages explain themselves: plain words, a list of rules, and no dead ends on the way to a decision."""

import re

from app.web.plain import GROUPS, in_groups, parts_of, steps_of
from core.harness import harnesses
from core.judge import parse_rule
from core.render import sentence
from tests.test_app import decide, finished, rules, site  # noqa: F401 (fixtures)


def written(unit: str, when: str, target: str, expect: str) -> dict:
    rule = {"when": when, "target": target, "expect": expect}
    text = sentence(parse_rule(rule, harnesses()[unit]), harnesses()[unit])
    return {"when_expr": when, "target": target, "expect_expr": expect, "sentence": text}


def test_a_rule_is_shown_as_when_and_then_without_losing_a_condition():
    harness = harnesses()["currencyRound"]
    rule = written("currencyRound", "amount is not null and (costing is null or costing != 'Y')", "result", "amount")
    parts = parts_of(rule, harness)
    assert parts["when"] == ["amount is not empty", "costing flag is empty or costing flag is not “Y”"]
    assert parts["then"] == "The rounded amount is the same as the amount."
    assert parts_of(written("currencyRound", "true", "error", "null"), harness) == {
        "when": [],
        "then": "The program finishes without an error.",
    }
    assert parts_of(rule | {"sentence": "Something approved long ago."}, harness) is None


def test_every_kind_of_rule_has_a_group():
    held = {"status": "held", "verdict": "SUPPORTED_WITHIN_TESTED_DOMAIN"}
    others = [{"status": s, "verdict": None} for s in ("held", "weak", "broken", "unstable", "cannot_test", "stale")]
    counts = {key: len(found) for key, found in in_groups([held, *others]).items()}
    assert (
        counts == {"strong": 1, "gaps": 2, "wrong": 2, "untested": 1, "decided": 1} and counts.keys() == GROUPS.keys()
    )


def test_the_steps_say_where_a_check_is():
    held, approved = {"status": "held", "verdict": None}, {"status": "approved", "verdict": None}

    def now(status, *found, url=None):
        steps = steps_of({"status": status, "pr_url": url}, in_groups(list(found)), 0)
        return [n for n, step in enumerate(steps, 1) if step["state"] == "now"]

    assert now("running") == [2] and now("ready", held, approved) == [3] and now("ready", approved) == [4]
    assert now("published", approved, url="https://x") == [] and now("cancelled", held) == []


def test_the_first_rule_can_be_decided_and_the_next_one_follows(finished):  # noqa: F811
    site, address = finished  # noqa: F811
    approver = site.browser("approver")
    first = approver.get(f"{address}/review").text
    assert ">Approve</button>" in first and "2 to decide" in first  # not one of the four that cannot be approved
    saved = decide(approver, rules(site)["Discount on the lines total"], checked="yes").headers["location"]
    other = rules(site)["No discount without a payment date"]["id"]
    assert saved == f"{address}/review?saved=approved&rule={other}"
    assert "Approved and saved" in approver.get(saved).text
    last = decide(approver, {"id": other}, outcome="rejected").headers["location"]
    assert "Nothing is left to decide" in approver.get(last).text


def test_all_rules_of_a_check_are_listed_by_result(finished):  # noqa: F811
    site, address = finished  # noqa: F811
    browser = site.browser("engineer")
    found = {}
    for key in GROUPS:
        page = browser.get(f"{address}?show={key}").text
        found[key] = set(re.findall(r"review\?rule=([0-9a-f-]+)", page)) if 'aria-current="true"' in page else set()
    assert len(set.union(*found.values())) == 5  # six rules, and one of them was replaced by its correction
    assert "AI got it wrong first" in browser.get(f"{address}?show=gaps").text
    row = re.search(rf'{address}">Open</a>', browser.get("/runs").text)
    assert row and '<td class="number">5</td>' in browser.get("/runs").text


def test_a_rule_that_cannot_be_approved_offers_no_approve_button(finished):  # noqa: F811
    site, address = finished  # noqa: F811
    rule = rules(site)["Uses a name that does not exist"]
    page = site.browser("approver").get(f"{address}/review?rule={rule['id']}").text
    assert "Nothing to do here" in page and ">Approve</button>" not in page and "no evidence for this rule" in page


def test_a_visitor_sees_what_vouch_is_and_nothing_from_the_database(finished):  # noqa: F811
    site, address = finished  # noqa: F811
    page = site.browser().get("/")
    assert page.status_code == 200 and "Open the demo" in page.text and "evals/REPORT.md" in page.text
    assert address not in page.text and "Sign out" not in page.text


def test_the_line_of_the_check_has_one_beat_for_each_tested_rule(finished):  # noqa: F811
    site, address = finished  # noqa: F811
    browser = site.browser("approver")
    home = browser.get("/").text
    assert 'class="paper"' in home and home.split('class="spike" d="')[1].split('"')[0].count("M") == 1  # 1 of 2
    fixed = rules(site)["No discount without a payment date"]
    page = browser.get(f"{address}/review?rule={fixed['id']}").text
    assert "tests of the first version, until one did not agree" in page and "recorded tests of this rule" in page


def test_the_review_page_lists_every_rule_beside_the_open_one(finished):  # noqa: F811
    site, address = finished  # noqa: F811
    page = site.browser("approver").get(f"{address}/review").text
    queue = page.split('class="queue"')[1].split("</nav>")[0]
    assert len(re.findall(r'href="\?rule=', queue)) == 5 and queue.count('aria-current="true"') == 1


def test_how_it_works_is_open_to_everybody(site):  # noqa: F811
    page = site.browser().get("/guide")
    assert page.status_code == 200 and "The four steps" in page.text and "Passing is not proof" in page.text
    assert 'href="/guide"' in site.browser().get("/login").text

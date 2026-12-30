"""The dashboard: the numbers must agree with what the other pages show."""

import re

from tests.test_app import decide, finished, rules, site, start  # noqa: F401 (fixtures)
from tests.test_impact import approved, copy_of, retest  # noqa: F401


def tiles(page: str) -> dict[str, int]:
    found = page.split('<dl class="tiles">')[1].split("</dl>")[0]
    return {name: int(n) for name, n in re.findall(r"<dt>([^<]+)</dt><dd>(\d+)", found)}


def test_an_empty_site_says_that_nothing_is_waiting(site):  # noqa: F811
    page = site.browser("engineer").get("/").text
    assert "Nothing is waiting for you" in page and "Not checked yet" in page and "hx-get" not in page
    assert set(tiles(page).values()) == {0}


def test_a_waiting_run_is_shown_and_the_page_renews_itself(site):  # noqa: F811
    address = start(site, site.browser("engineer")).headers["location"]
    page = site.browser("engineer").get("/").text
    assert "0 of 1 function finished" in page and address in page and 'hx-trigger="every 5s"' in page


def test_the_numbers_follow_the_decisions(finished):  # noqa: F811
    site, address = finished  # noqa: F811
    approver = site.browser("approver")
    before = approver.get("/").text
    assert tiles(before) == {
        "Waiting for your decision": 2, "Approved rules": 0, "Approved, need a new test": 0,
        "Wrong rules caught": 1, "Functions we can test": 14,
    }  # fmt: skip
    assert f"{address}/review" in before and "no rule explains" in before
    decide(approver, rules(site)["Discount on the lines total"], checked="yes")
    after = tiles(approver.get("/").text)
    assert (after["Waiting for your decision"], after["Approved rules"]) == (1, 1)
    assert "1 to decide" in approver.get(f"{address}/review").text  # the two pages must agree


def test_the_top_of_the_page_shows_every_rule_and_a_real_mistake(finished):  # noqa: F811
    site, address = finished  # noqa: F811
    page = site.browser("approver").get("/").text
    top = page.split("<figure>")[1].split("</figure>")[0]
    assert len(re.findall(r'<a class="q ', top)) == 5  # one square for each rule, in its last version
    assert "The AI got 1 of 2 rules wrong" in page and "One mistake it made" in page
    fixed = site.db.one("SELECT id FROM rule WHERE origin = 'ai_repair'")["id"]
    assert f'{address}/review?rule={fixed}">See the evidence' in page


def test_all_rules_that_are_out_of_date_are_tested_again_from_the_dashboard(approved):  # noqa: F811
    engineer = approved.browser("engineer")
    assert engineer.post("/impact", key="z" * 20).status_code == 409  # nothing is out of date
    approved.db.run("UPDATE rule SET status = 'stale' WHERE status = 'approved'")
    page = engineer.get("/").text
    assert "1 approved rule must be tested again" in page and "Test again, without AI" in page
    address = retest(approved, part="")
    assert copy_of(approved)["status"] == "held"
    assert "because they were out of date" in engineer.get(address).text


def test_a_retest_that_held_asks_for_nothing_while_the_approval_stands(approved):  # noqa: F811
    before = tiles(approved.browser("engineer").get("/").text)
    retest(approved)
    assert copy_of(approved)["status"] == "held"
    assert tiles(approved.browser("engineer").get("/").text) == before

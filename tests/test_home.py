"""The dashboard: the numbers must agree with what the other pages show."""

import re

from tests.test_app import decide, finished, rules, site, start  # noqa: F401 (fixtures)
from tests.test_impact import approved, copy_of, retest  # noqa: F401


def tiles(page: str) -> dict[str, int]:
    return {name: int(n) for name, n in re.findall(r"<dt>([^<]+)</dt><dd>(\d+)", page)}


def test_an_empty_site_says_that_nothing_is_waiting(site):  # noqa: F811
    page = site.browser("engineer").get("/").text
    assert "Nothing is waiting for you" in page and "Not checked yet" in page and "hx-get" not in page
    assert set(tiles(page).values()) == {0}


def test_a_waiting_run_is_shown_and_the_page_renews_itself(site):  # noqa: F811
    address = start(site, site.browser("engineer")).headers["location"]
    page = site.browser("engineer").get("/").text
    assert "0 of 1 unit finished" in page and address in page and 'hx-trigger="every 5s"' in page


def test_the_numbers_follow_the_decisions(finished):  # noqa: F811
    site, address = finished  # noqa: F811
    approver = site.browser("approver")
    before = approver.get("/").text
    assert tiles(before) == {
        "Waiting for a decision": 5, "Approved and in date": 0, "Approved, now out of date": 0,
        "Rules that broke in a test": 1, "Code units ready to test": 14,
    }  # fmt: skip
    assert f"{address}/review" in before and "no rule explains" in before
    decide(approver, rules(site)["Discount on the lines total"], checked="yes")
    after = tiles(approver.get("/").text)
    assert (after["Waiting for a decision"], after["Approved and in date"]) == (4, 1)
    assert "4 to decide" in approver.get(f"{address}/review").text  # the two pages must agree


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

"""Each test here is a bug that a hostile tester found on 27 December 2026, so that none of them comes back."""

import uuid
from datetime import date
from decimal import Decimal

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.config import load
from core.harness import base_case, harnesses
from core.judge import Outcome, judge, parse_rule
from oracle.access import NoDatabase
from postgres.build import build
from scripts.migrate import migrate
from tests.fake_site import Site
from tests.test_app import decide, finished, rules, site, start  # noqa: F401 (fixtures)
from tests.test_impact import approved, copy_of, retest  # noqa: F401

TODAY = date(2026, 12, 27)


@pytest.fixture
def pages(empty_database):
    """The site without a test database, which is enough for pages and forms."""
    migrate(empty_database)
    made = Site(empty_database, NoDatabase())
    with TestClient(made.app):
        yield made


def test_strange_addresses_get_a_clear_answer_and_never_a_crash(pages):
    browser = pages.browser("engineer")
    expected = {
        "/ops?run=": 200, "/ops/audit.csv?run=": 200, "/ops?run=junk": 422, "/runs/junk": 404, "/impact?part=": 200,
        "/impact?part=%00": 404, "/nothing": 404, "/%00": 404, f"/runs/{uuid.uuid4()}": 404,
        "/study/%00%00%00%00%00%00": 404,
    }  # fmt: skip
    assert {path: browser.get(path).status_code for path in expected} == expected
    assert browser.http.head("/healthz").status_code == 200


def test_text_that_cannot_be_stored_is_refused_politely(pages):
    assert pages.browser().post("/login", username="a\x00b", password="x").status_code == 422
    reply = pages.browser("approver").post("/gaps/99999999999999999999", resolution="explained")
    assert reply.status_code in (409, 422)


def test_a_huge_form_is_refused_before_it_is_read(pages):
    assert pages.browser().post("/login", username="a", password="x", junk="y" * 3_000_000).status_code == 413
    chunks = (part for part in [b"username=a"])  # sent without saying how long it is
    assert pages.browser().http.post("/login", content=chunks).status_code == 413


def test_signing_out_also_ends_a_copy_of_the_cookie(pages):
    browser, other = pages.browser("engineer"), pages.browser("engineer")
    thief = TestClient(pages.app, follow_redirects=False)
    thief.cookies.update(dict(browser.http.cookies))
    assert thief.get("/runs").status_code == 200
    browser.post("/logout")
    assert thief.get("/runs").headers["location"] == "/login"
    assert other.get("/runs").status_code == 200  # another person with the same demo account stays signed in


def test_a_made_up_address_does_not_dodge_the_login_lock(empty_database):
    migrate(empty_database)
    pages = Site(empty_database, NoDatabase())
    object.__setattr__(pages.app.state.settings, "address_header", "cf-connecting-ip")
    with TestClient(pages.app):
        codes = []
        for n in range(7):
            browser = pages.browser()
            browser.http.headers |= {"X-Forwarded-For": f"203.0.113.{n}", "CF-Connecting-IP": "198.51.100.1"}
            codes.append(browser.post("/login", username="approver", password="wrong").status_code)
        assert codes == [401] * 5 + [429] * 2


def test_an_update_of_the_styles_shows_at_once(pages):
    assert pages.browser().get("/static/style.css").headers["cache-control"] == "no-cache"
    assert pages.browser().get("/login").headers["cache-control"] == "no-store"


def test_a_cancelled_retest_leaves_no_rule_waiting_and_offers_no_decision(approved):  # noqa: F811
    address = approved.browser("engineer").post("/impact", part="invoiceDiscount", key="q" * 20).headers["location"]
    approved.browser("engineer").post(f"{address}/cancel")
    copy = copy_of(approved)
    assert copy["status"] == "cannot_test" and "cancelled" in copy["verdict_why"][0]
    page = approved.browser("approver").get(f"{address}/review").text
    assert "This check was cancelled" in page and "<textarea" not in page
    assert "rules cannot be decided" in page and "waits for you" not in approved.browser("engineer").get(address).text
    refused = decide(approved.browser("approver"), copy, outcome="rejected")
    assert refused.status_code == 409 and "cancelled" in refused.text


def test_an_approval_after_publishing_is_not_lost_silently(approved):  # noqa: F811
    run = f"/runs/{approved.db.one('SELECT id FROM run')['id']}"
    engineer = approved.browser("engineer")
    engineer.post(f"{run}/publish")
    assert "approved after the pull request" not in engineer.get(run).text
    late = rules(approved)["No discount without a payment date"]
    assert decide(approved.browser("approver"), late, checked="yes").status_code == 303
    assert "1 approved after the pull request was opened" in engineer.get(run).text


def verdict(expect, bad, run):
    harness = harnesses()["currencyRound"]
    rule = parse_rule({"when": "true", "target": "result", "expect": expect}, harness)
    return judge(rule, [base_case(harness, TODAY) | bad], TODAY, harness, run)


def test_a_found_break_is_not_hidden_when_the_rule_cannot_be_calculated_for_a_simpler_input():
    """The normal precision is 2, so making the input simpler divides by zero."""
    found = verdict(
        "amount / (std_precision - 2)", {"std_precision": Decimal(3)}, lambda *_: Outcome("ok", {"result": Decimal(1)})
    )
    assert found.status == "broken" and found.checks[-1].minimal


def test_running_out_of_time_is_not_called_a_different_result():
    answers = iter([Outcome("ok", {"result": Decimal(1)}), Outcome("timeout"), Outcome("timeout")])
    found = verdict("77", {}, lambda *_: next(answers))
    assert found.status == "unstable" and "ran out of time" in found.reason


@pytest.mark.parametrize("amount", ["three", "NaN", "-1", "Infinity"])
def test_a_wrong_budget_stops_the_start_with_a_clear_message(amount):
    with pytest.raises(SystemExit, match="AI_BUDGET_DAY_USD must be an amount"):
        load({"APP_ENV": "dev", "SECRET_KEY": "x", "DATABASE_URL": "postgresql://x", "AI_BUDGET_DAY_USD": amount})


def test_the_database_of_the_app_is_never_wiped(empty_database):
    with pytest.raises(SystemExit, match="SANDBOX_URL"):  # also on a developer's computer
        load({"SECRET_KEY": "x", "DATABASE_URL": "postgresql://x", "SANDBOX_URL": "postgresql://x"})
    migrate(empty_database)
    with pytest.raises(ValueError, match="not wiped"):  # also if the address is written in another way
        build(empty_database)
    with psycopg.connect(empty_database) as db:
        assert db.execute("SELECT count(*) FROM schema_migration").fetchone()[0] > 0

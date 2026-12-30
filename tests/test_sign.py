"""Several rules approved together. Only solid ones, only by an approver, and each with its own record."""

import pytest

from tests.test_app import finished, rules, site  # noqa: F401 (fixtures)

SOLID = "UPDATE rule SET status = 'held', verdict = 'SUPPORTED_WITHIN_TESTED_DOMAIN', not_tested = '[]' WHERE id = %s"
FORM = {"reason": "Read against the contract", "checked": "yes"}


@pytest.fixture
def two(finished):  # noqa: F811
    """A finished run with two solid rules, and the other rules as they came out."""
    where, address = finished
    pair = [rules(where)[t]["id"] for t in ("No discount without a payment date", "Discount on the lines total")]
    for rule_id in pair:
        where.db.run(SOLID, [rule_id])
    return where, address, pair


def decisions(where) -> int:
    return where.db.one("SELECT count(*) AS n FROM decision")["n"]


def test_two_rules_are_signed_together_and_each_has_its_record(two):
    where, address, pair = two
    approver = where.browser("approver")
    assert "Sign 2 solid rules" in approver.get(address).text
    page = approver.get(f"{address}/sign").text
    assert "Read and sign 2 solid rules" in page and all(str(rule_id) in page for rule_id in pair)
    assert approver.post(f"{address}/sign", rules=[str(i) for i in pair], **FORM).status_code == 303
    rows = where.db.all("SELECT * FROM decision d JOIN rule r ON r.id = d.rule_id")
    assert len(rows) == 2 and {r["status"] for r in rows} == {"approved"}
    assert {r["reason"] for r in rows} == {FORM["reason"]}
    assert where.db.one("SELECT count(*) AS n FROM audit_event WHERE action = 'decision'")["n"] == 2
    assert "Nothing to sign here" in approver.get(f"{address}/sign").text


def test_what_was_not_tested_is_on_the_page_without_a_click(two):
    where, address, pair = two
    where.db.run("""UPDATE rule SET scope = '["Only one client was tried"]' WHERE id = %s""", [pair[0]])
    page = where.browser("approver").get(f"{address}/sign").text
    before = page.split("Only one client was tried")[0]
    assert "What was not tested" in before and before.count("<details") == before.count("</details>")


def test_a_rule_that_was_unticked_stays_open(two):
    where, address, pair = two
    assert where.browser("approver").post(f"{address}/sign", rules=[str(pair[0])], **FORM).status_code == 303
    assert decisions(where) == 1
    assert where.db.one("SELECT status FROM rule WHERE id = %s", [pair[1]])["status"] == "held"


@pytest.mark.parametrize(
    "change",
    [
        "status = 'broken'",
        "status = 'weak'",
        "verdict = 'INSUFFICIENT_EVIDENCE'",
        """not_tested = '["Several holidays"]'""",
    ],
)
def test_one_doubtful_rule_stops_all_of_them(two, change):
    where, address, pair = two
    where.db.run(f"UPDATE rule SET {change} WHERE id = %s", [pair[1]])
    approver = where.browser("approver")
    assert str(pair[1]) not in approver.get(f"{address}/sign").text
    assert approver.post(f"{address}/sign", rules=[str(i) for i in pair], **FORM).status_code == 409
    assert decisions(where) == 0


@pytest.mark.parametrize("missing", [{"reason": "ok"}, {"checked": ""}, {"rules": []}])
def test_a_reason_a_tick_and_a_rule_are_needed(two, missing):
    where, address, pair = two
    form = {"rules": [str(i) for i in pair]} | FORM | missing
    assert where.browser("approver").post(f"{address}/sign", **form).status_code == 422
    assert decisions(where) == 0


def test_an_engineer_and_a_stopped_run_cannot_sign(two):
    where, address, pair = two
    form = {"rules": [str(i) for i in pair]} | FORM
    engineer = where.browser("engineer")
    assert "Only an approver can sign" in engineer.get(f"{address}/sign").text
    assert engineer.post(f"{address}/sign", **form).status_code == 403
    where.db.run("UPDATE run SET status = 'cancelled'")
    assert where.browser("approver").post(f"{address}/sign", **form).status_code == 409
    assert decisions(where) == 0

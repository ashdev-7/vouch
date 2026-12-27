"""Every kind of node has words, and brackets keep the meaning."""

import pytest

from core.harness import harnesses
from core.judge import parse_rule
from core.render import sentence
from core.sources import CACHE

pytestmark = pytest.mark.skipif(not CACHE.exists(), reason="run scripts/fetch_adempiere.py first")


def words(when, expect, target="result", unit="invoiceDiscount"):
    harness = harnesses()[unit]
    return sentence(parse_rule({"when": when, "target": target, "expect": expect}, harness), harness)


@pytest.mark.parametrize(
    ("when", "expect", "text"),
    [
        ("true", "0", "Always, the discount is 0."),
        ("pay_date is null", "null", "When payment date is empty, the discount is empty."),
        ("pay_date is not null", "1", "When payment date is not empty, the discount is 1."),
        ("doc_date <= today", "1", "When document date is on or before today, the discount is 1."),
        ("today > doc_date", "1", "When today is after document date, the discount is 1."),
        ("doc_date == date'2026-01-10'", "1", "When document date is 10 January 2026, the discount is 1."),
        ("grand_total <= 5", "1", "When grand total is at most 5, the discount is 1."),
        ("line_basis in ('Y','N')", "1", "When line basis flag is “Y” or “N”, the discount is 1."),
        ("not (grand_total < 5)", "-1", "When it is not true that (grand total is less than 5), the discount is −1."),
        ("(grand_total > 1 or discount > 1) and line_basis != 'Y'", "1",
         "When (grand total is more than 1 or discount percent is more than 1) and line basis flag is not “Y”, "
         "the discount is 1."),
        ("true", "(grand_total + 1) * 2 - total_lines / 3",
         "Always, the discount is (grand total + 1) × 2 − lines total ÷ 3."),
        ("true", "round(grand_total, 1)", "Always, the discount is grand total, rounded to 1 place."),
        ("true", "abs(floor(grand_total))", "Always, the discount is (grand total rounded down) without its sign."),
        ("true", "max(1, 2, 3)", "Always, the discount is the largest of 1, 2 and 3."),
        ("true", "coalesce(discount, 0)", "Always, the discount is discount percent (or 0 if that is empty)."),
        ("true", "if(line_basis == 'Y', 1, 2)", "Always, the discount is 1 if line basis flag is “Y”, otherwise 2."),
        ("true", "days_between(doc_date, today)",
         "Always, the discount is the number of days from document date to today."),
        ("true", "day_of_month(doc_date)", "Always, the discount is the day of the month of document date."),
        ("pay_date == last_of_month(trunc_date(doc_date))", "1",
         "When payment date is the last day of the month of document date, the discount is 1."),
        ("pay_date == add_months(first_of_month(doc_date), 1)", "1",
         "When payment date is (the first day of the month of document date) plus 1 month, the discount is 1."),
        ("pay_date < add_days(doc_date, 3)", "1",
         "When payment date is before document date plus 3 days, the discount is 1."),
        ("pay_date is not null and weekday(pay_date) in (6, 7)", "0",
         "When payment date is not empty and payment date is a Saturday or a Sunday, the discount is 0."),
        ("weekday(pay_date) != 1", "0", "When payment date is not a Monday, the discount is 0."),
        ("weekday(pay_date) > 5", "0",
         "When the weekday number of payment date (Monday is 1) is more than 5, the discount is 0."),
        ("line_basis not in ('Y','N')", "0", "When line basis flag is not “Y” or “N”, the discount is 0."),
        ("true", "concat('A', 1)", "Always, the discount is “A” followed by 1."),
    ],
)  # fmt: skip
def test_sentences(when, expect, text):
    assert words(when, expect) == text


def test_errors():
    assert words("true", "20100", "error") == "Always, the program stops with error 20100."
    assert words("true", "null", "error") == "Always, the program finishes without an error."


def test_a_sentence_names_the_empty_case():
    """The second audit, W6: "is not D" sounds true for an empty sign, and the check says no."""
    harness = harnesses()["acctBalance"]

    def words(when, expect):
        return sentence(parse_rule({"when": when, "target": "result", "expect": expect}, harness), harness)

    text = words("account_id == 9601", "if(account_sign != 'D', credit - debit, debit - credit)")
    assert "otherwise (also if account sign is empty)" in text
    assert "is not “D” and not empty" in words("account_sign != 'D'", "0")
    assert "is not “D” or “C” and not empty" in words("account_sign not in ('D','C')", "0")
    assert "or account sign is empty" in words("not (account_sign == 'D')", "0")
    tested = words("account_sign is not null", "if(account_sign != 'D', credit, debit)")
    assert "also if" not in tested and "and not empty" not in tested


@pytest.mark.parametrize("unit", ["day", "month"])
def test_today_can_be_part_of_a_number_of_days(unit):
    """The final audit, F-02: this normal date made the whole unit fail."""
    assert words("true", f"add_{unit}s(today, -day_of_month(today))", unit="paymentTermDueDate").count("today") == 2

"""Wrong rules that once passed with high confidence. None of them may be called supported again.

S1 to S9 come from the audit of 27 December 2026, which broke the engine with them. Each one is wrong in a place that
the tests of that day never tried. The same tests run on Oracle in CI (tests/test_oracle.py).
"""

from datetime import date
from decimal import Decimal

import pytest

from core.confidence import DISPROVED, INSUFFICIENT, SUPPORTED
from core.harness import base_case, harnesses
from core.judge import parse_rule
from core.language import evaluate
from evals.engine_trial import TRUE_RULES
from evals.held_out import WRONG
from evals.tester import Tester

TERM = "term_id == 9301 and next_business_day == 'N' and pay_date <= add_days(doc_date, discount_days + grace_days)"
INVOICE = (
    "line_basis == 'N' and schedule_valid == 'N' and next_business_day == 'N' "
    "and pay_date <= add_days(doc_date, discount_days + grace_days)"
)
SCHEDULE = "schedule_valid == 'Y' and schedule_id == {} and grand_total != 0 and total_lines != 0 and "
NO_CHARGE = "(charge_id is null or charge_id == 0) and currency == target_currency and "
BOTH_COUNT = (
    "multiplier is not null and currency1 == invoice_currency and currency2 == invoice_currency "
    "and status1 in ('CO','CL') and status2 in ('CO','CL')"
)
AUDIT = {  # what is wrong with it: (unit, when, expect, the verdicts that are allowed)
    "S1 capped at 100 percent": (
        "paymentTermDiscount", TERM, "coalesce(round(amount * min(discount, 100) / 100, 2), 0)", {DISPROVED}),
    "S2 a negative discount counts as 0": (
        "paymentTermDiscount", TERM, "coalesce(round(amount * max(discount, 0) / 100, 2), 0)", {DISPROVED}),
    "S3 never more than 5000": (
        "paymentTermDiscount", TERM, "coalesce(min(round(amount * discount / 100, 2), 5000), 0)", {DISPROVED}),
    "S4 credit memos give no discount": (
        "invoiceDiscount", INVOICE, "round(max(grand_total, 0) * discount / 100, 2)", {DISPROVED}),
    "S5 negative net days count as 0": (
        "paymentTermDueDate", "term_id == 9501 and due_fixed == 'N'", "add_days(doc_date, max(net_days, 0))",
        {DISPROVED}),
    "S6 only drafts and voided ones are left out": (
        "paymentAllocated", NO_CHARGE + "status not in ('DR','VO')", "round(coalesce(amount1 + amount2, 0), 2)",
        {DISPROVED}),
    "S7 there are only two allocations": (
        "invoicePaid", BOTH_COUNT,
        "round(coalesce(amount1 + discount1 + write_off1 + amount2, 0), 2) * multiplier", {INSUFFICIENT}),
    "S8 the day decides, not the time": (
        "invoiceDiscount", SCHEDULE.format(101) + "pay_date >= schedule_date", "schedule_amount", {INSUFFICIENT}),
    "T1 grace days are taken off": (  # found in the engine trial, not in the audit
        "paymentTermDiscount", TERM.replace("+ grace_days", "- grace_days"),
        "coalesce(round(amount * discount / 100, 2), 0)", {DISPROVED}),
    "T2 grace days are taken off the second deadline": (
        "paymentTermDiscount",
        TERM.replace("<=", ">") + " and pay_date <= add_days(doc_date, discount_days2 - grace_days)",
        "round(coalesce(amount, 0) * discount2 / 100, 2)", {DISPROVED}),
    "R153 a day count that lands on a month end": (  # labelled wrong by the developer, then called supported
        "paymentTermDueDate",
        "term_id == 9501 and due_fixed == 'Y' and day_of_month(doc_date) > cutoff + 1 "
        "and fix_day > day_of_month(last_of_month(doc_date))",
        "add_days(add_months(first_of_month(doc_date), month_offset + 2), "
        "fix_day - day_of_month(last_of_month(doc_date)) - 1)", {DISPROVED}),
    "R022 the program cuts the hour off, the rule does not": (
        "paymentTermDueDate", "term_id is null and doc_date is not null", "doc_date", {INSUFFICIENT}),
    "S9 a schedule that is not in our tests gives 0": (
        "invoiceDiscount", SCHEDULE.format(102) + "(schedule_date is null or pay_date < schedule_date)", "0",
        {INSUFFICIENT}),
}  # fmt: skip


@pytest.fixture(scope="module")
def tester(trial):
    return Tester(trial.open, trial.is_valid, "postgres")


def report_on(tester, unit: str, when: str, expect: str) -> dict:
    return tester.report({"unit": unit, "when": when, "target": "result", "expect": expect})


def reasons(found: dict) -> str:
    return f"{found['status']}, {found['verdict']}, not tested: {found['not_tested']}"


@pytest.mark.parametrize("name", AUDIT)
def test_a_wrong_rule_is_never_supported(tester, name):
    unit, when, expect, allowed = AUDIT[name]
    found = report_on(tester, unit, when, expect)
    assert found["verdict"] in allowed, reasons(found)
    assert found["verdict"] == DISPROVED or found["not_tested"], "it must say what is missing"


@pytest.mark.parametrize("number", range(len(TRUE_RULES)))
def test_true_rules_survive(tester, number):
    found = report_on(tester, *TRUE_RULES[number])
    assert found["verdict"] in (SUPPORTED, INSUFFICIENT), (TRUE_RULES[number], reasons(found), found.get("changed"))


def test_support_is_still_possible_and_names_its_domain(tester):
    """If nothing could ever be supported, the verdict would say nothing."""
    found = [report_on(tester, *rule) for rule in TRUE_RULES if rule[0] in ("currencyRound", "acctBalance")]
    supported = [rule for rule in found if rule["verdict"] == SUPPORTED]
    assert len(supported) == len(found)
    assert supported[0]["domain"]["amount"].startswith("-64.715 to 1234500")


@pytest.mark.parametrize("number", range(len(WRONG)))
def test_a_held_out_wrong_rule_is_never_supported(tester, number):
    unit, when, expect, _ = WRONG[number]
    found = report_on(tester, unit, when, expect)
    assert found["verdict"] in (DISPROVED, INSUFFICIENT), reasons(found)


PAID = (
    "term_id == 9301 and next_business_day == 'N' and pay_date <= add_days(doc_date, discount_days + grace_days) "
    "and amount is not null"
)
SECOND_AUDIT = {  # the second audit, W1 to W5: (unit, when, expect, an input that shows the mistake)
    "W1 rounded to 3 places": (
        "acctBalance", "account_id == 0", "round(debit - credit, 3)",
        {"account_id": Decimal(0), "debit": Decimal("100.0004"), "credit": Decimal(0)}),
    "W2 the amount is rounded first": (
        "paymentTermDiscount", PAID, "round(round(amount, 2) * discount / 100, 2)",
        {"amount": Decimal("1.004"), "discount": Decimal(200)}),
    "W3 rounded to 4 places": (
        "currencyConvert", "from_currency == to_currency", "round(amount, 4)",
        {"to_currency": Decimal(91101), "amount": Decimal("0.00004")}),
    "W4 capped if four things are true": (
        "paymentTermDiscount", PAID,
        "if(amount > 5000 and discount > 50 and pay_date == doc_date and discount_days == 30, 2500, "
        "round(amount * discount / 100, 2))",
        {"amount": Decimal(9000), "discount": Decimal(60), "discount_days": Decimal(30),
         "pay_date": date(2026, 1, 7)}),
    "W5 due at once if three things are true": (
        "paymentTermDueDate", "term_id == 9501 and due_fixed == 'N'",
        "if(day_of_month(doc_date) == 29 and net_days == 45 and month_offset == 12, doc_date, "
        "add_days(doc_date, net_days))",
        {"due_fixed": "N", "doc_date": date(2028, 2, 29), "net_days": Decimal(45), "month_offset": Decimal(12)}),
}  # fmt: skip


@pytest.mark.parametrize("name", SECOND_AUDIT)
def test_the_second_audits_rules_are_really_wrong(tester, name):
    unit, when, expect, changes = SECOND_AUDIT[name]
    harness = harnesses()[unit]
    sandbox, today = tester.sandbox(unit)
    env = base_case(harness, today) | changes
    rule = parse_rule({"when": when, "target": "result", "expect": expect}, harness)
    assert evaluate(rule.when, env | {"today": today}) is True
    assert sandbox.run(env, today).values["result"] != evaluate(rule.expect, env | {"today": today})


@pytest.mark.parametrize("seed", range(1, 6))
@pytest.mark.parametrize("name", SECOND_AUDIT)
def test_no_seed_supports_a_rule_of_the_second_audit(tester, name, seed):
    unit, when, expect, _ = SECOND_AUDIT[name]
    found = tester.report({"unit": unit, "when": when, "target": "result", "expect": expect}, seed=seed)
    allowed = {DISPROVED} if name[:2] in ("W1", "W2", "W3") else {DISPROVED, INSUFFICIENT}
    assert found["verdict"] in allowed, reasons(found)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_rule_that_names_today_is_never_supported(tester, seed):
    """The final audit, F-03: true today, wrong tomorrow."""
    today = tester.sandbox("acctBalance")[1]
    rule = {"unit": "acctBalance", "when": "account_id == 0", "target": "result",
            "expect": f"(debit - credit) * day_of_month(today) / {today.day}"}  # fmt: skip
    found = tester.report(rule, seed=seed)
    assert found["verdict"] == INSUFFICIENT, reasons(found)
    assert any(str(today) in gap for gap in found["not_tested"])

"""The same facts written down in another way, for example one amount in two allocations."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal

import pytest

from ai.extract import facts
from core.blind import gaps_of
from core.harness import harnesses
from core.judge import Outcome, attack, parse_rule
from core.language import parse


def as_stored(harness) -> dict:
    return {name: spare.base for name, spare in harness.spares.items()}


def round_up(value, cents):
    return value.quantize(cents, ROUND_HALF_UP)


TODAY = date(2026, 12, 31)
PAID = harnesses()["paymentAvailable"]
WHEN = "charge_id is null and receipt == 'Y' and pay_amount is not null and status == 'CO'"
LIMIT = "Another number of allocations"


def available(env: dict, lines) -> Outcome:
    env = as_stored(PAID) | env
    amounts = [env["allocated"] if env["link"] is not None else Decimal(0)]
    if env["spare_link"] is not None and env["spare_status"] in ("CO", "CL"):
        amounts.append(env["spare_amount"])
    return Outcome("ok", {"result": env["pay_amount"] - sum(amounts[:lines])})


def judged(lines: int, expect: str = "pay_amount - allocated"):
    rule = parse_rule({"when": WHEN, "expect": expect, "target": "result"}, PAID)
    verdict = attack(rule, PAID, "", TODAY, lambda env, _fresh=False: available(env, lines))
    return verdict, gaps_of(rule, PAID, verdict, TODAY)


def test_a_rule_that_survives_two_allocations_has_no_such_gap():
    verdict, gaps = judged(lines=2)
    assert verdict.status == "held" and set(verdict.retold.values()) == {""}
    assert not any(LIMIT in gap for gap in gaps)


def test_a_program_that_reads_only_the_first_allocation_is_noticed():
    verdict, gaps = judged(lines=1)
    assert verdict.status == "held"  # with one allocation the rule is right
    assert any(LIMIT in gap and "in two allocations" in gap and "the rule says" in gap for gap in gaps)


def test_no_effect_is_tried_there_too():
    assert set(judged(2, "unaffected_by(rate)")[0].retold.values()) == {""}


def test_the_ai_never_sees_the_spare_rows():
    told = facts(PAID)
    assert not any("91502" in line for line in told)
    assert any("C_ALLOCATIONLINE_ID = 91501" in line for line in told) and any("XVE" in line for line in told)


@pytest.mark.parametrize("name", harnesses())
def test_every_retelling_can_be_read(name):
    harness = harnesses()[name]
    for limit in harness.not_tested:
        for way in limit.retold:
            for text in (way.when, *way.set.values()):
                parse(text, set(harness.variables))


def test_rounding_each_part_is_noticed():
    """The program rounds every allocation. A rule that rounds the total is right for one, and a cent off for two."""

    def program(env, _fresh=False):
        env = as_stored(PAID) | env
        parts = [env["allocated"]] if env["link"] is not None else []
        if env["spare_link"] is not None and env["spare_status"] in ("CO", "CL"):
            parts.append(env["spare_amount"])
        cents = Decimal("0.01")
        return Outcome("ok", {"result": sum((round_up(p * env["rate"], cents) for p in parts), Decimal(0))})

    when = "charge_id is null and status == 'CO' and currency == 91501 and payment_currency == 91500 and rate != 0"
    rule = parse_rule({"when": when, "expect": "round(allocated * rate, 2)", "target": "result"}, PAID)
    verdict = attack(rule, PAID, "", TODAY, program)
    assert verdict.status == "held"
    assert any("in two allocations" in example for example in verdict.retold.values())


def test_a_fixed_euro_rate_is_not_the_stored_rate():
    """A rule "no stored rate gives nothing" is wrong for two euro-area currencies, and the approver has to be told."""
    unit = harnesses()["currencyConvert"]

    def program(env, _fresh=False):
        env = as_stored(unit) | env
        return Outcome("ok", {"result": env["amount"] * 3 if env["to_member"] == "Y" else None})

    when = "amount != 0 and from_currency == 91101 and to_currency == 91102 and rate is null"
    rule = parse_rule({"when": when, "expect": "null", "target": "result"}, unit)
    verdict = attack(rule, unit, "", TODAY, program)
    assert any("euro-area" in gap and "the rule says" in gap for gap in gaps_of(rule, unit, verdict, TODAY))

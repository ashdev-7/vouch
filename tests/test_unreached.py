"""A rule can hold and still be wrong in a part that no input reached. An outside review found it on 27 December."""

from datetime import date

import pytest

from core.harness import base_case, harnesses
from core.inputs import generate
from core.judge import parse_rule
from core.unreached import unreached

pytestmark = pytest.mark.source
TODAY = date(2026, 12, 27)


def rule(expect, when="true"):
    harness = harnesses()["invoiceDiscount"]
    return harness, parse_rule({"when": when, "target": "result", "expect": expect}, harness)


def gaps(expect, when="true", **changes):
    harness, parsed = rule(expect, when)
    env = base_case(harness, TODAY) | {"today": TODAY}
    return unreached(parsed.when, parsed.expect, harness, [env, env | changes])


def test_a_limit_that_no_input_passed_is_named():
    from decimal import Decimal

    assert gaps("min(discount, 100)") == ["No input where 100 decided: the smallest of discount percent and 100"]
    assert gaps("min(discount, 100)", discount=Decimal(101)) == []
    assert gaps("if(discount > 100, 1, 0)") == ["No input where discount percent is more than 100"]
    assert gaps("coalesce(pay_date, today)") == ["No input where payment date is empty"]
    assert gaps("0", "discount == 2 or discount == 77") == ["No input where discount percent is 77"]
    assert gaps("grand_total * discount") == []


@pytest.mark.parametrize(
    "expect, name, beyond",
    [("min(discount, 100)", "discount", 100), ("if(grand_total * 2 > 50000, 1, 0)", "grand_total", 25000),
     ("min(max(grand_total - 77777, 0), 1)", "grand_total", 77777)],
)  # fmt: skip
def test_inputs_are_aimed_past_the_limits_in_a_rule(expect, name, beyond):
    harness, parsed = rule(expect)
    inputs = generate(harness, [parsed.when, parsed.expect], "", TODAY, 1)
    assert any(env[name] > beyond for env in inputs) and any(env[name] < beyond for env in inputs)

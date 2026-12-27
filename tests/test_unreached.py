"""A rule can hold and still be wrong in a part that no input reached. An outside review found it on 27 December."""

from datetime import date

import pytest

from core.harness import base_case, harnesses
from core.inputs import generate, untried_limits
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


def test_a_branch_needs_all_its_conditions_at_once():
    """The second audit, W4: each condition was true at some time, and never all of them together."""
    from decimal import Decimal

    harness, parsed = rule("if(grand_total > 5000 and discount > 50, 1, 0)")
    env = base_case(harness, TODAY) | {"today": TODAY}
    high, much = {"grand_total": Decimal(9000)}, {"discount": Decimal(60)}

    def missing(*inputs):
        return unreached(parsed.when, parsed.expect, harness, [env, *(env | i for i in inputs)])

    assert any("grand total is more than 5000 and discount" in gap for gap in missing(high, much))
    assert missing(high, much, high | much) == []


def test_an_inner_branch_counts_only_where_the_outer_one_was_taken():
    from decimal import Decimal

    expect = "if(discount > 50, if(grand_total > 5000, 1, 2), 3)"
    found = gaps(expect, discount=Decimal(60))
    assert found == ["No input where grand total is more than 5000, in the part for discount percent is more than 50"]


def test_inputs_are_aimed_at_the_whole_condition_of_a_branch():
    harness, parsed = rule("if(grand_total > 7777 and discount > 77 and pay_date == doc_date, 1, 0)")
    for seed in range(1, 6):
        inputs = generate(harness, [parsed.when, parsed.expect], "", TODAY, seed)
        full = [e for e in inputs if None not in (e["grand_total"], e["discount"], e["pay_date"])]
        assert any(e["grand_total"] > 7777 and e["discount"] > 77 and e["pay_date"] == e["doc_date"] for e in full)


def test_a_limit_in_the_code_that_no_input_came_near_is_named():
    from decimal import Decimal

    harness = harnesses()["invoiceDiscount"]
    env = base_case(harness, TODAY)
    code = "IF p_amount > 44444 THEN RETURN 0; END IF;"
    assert untried_limits(code, harness, [env]) == ["No input near these numbers in the code: 44444"]
    assert untried_limits(code, harness, [env, env | {"grand_total": Decimal(44445)}]) == []

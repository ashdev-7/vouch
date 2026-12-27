"""A rule can hold and still be wrong in a part that no input reached. An outside review found it on 27 December."""

from datetime import date

import pytest

from core.harness import base_case, harnesses
from core.inputs import generate
from core.judge import parse_rule
from core.language import parse
from core.limits import constants, unread, untried_limits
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
    always = parse("true", set())
    [gap, *_] = untried_limits(code, harness, [env], always, TODAY)
    assert "44444" in gap
    numbers = [n for n, v in harness.variables.items() if v.type == "number" and not v.is_id]
    near, zero = ({n: Decimal(value) for n in numbers} for value in (44444, 0))
    assert untried_limits(code, harness, [env | zero, env | near], always, TODAY) == []
    outside = parse("grand_total < 100", {"grand_total"})  # the rule itself says nothing about 44444
    others = {n: v for n, v in near.items() if n != "grand_total"}
    assert (
        untried_limits(code, harness, [env | zero, env | {"grand_total": Decimal(1)} | others], outside, TODAY) == []
    )


def test_every_way_to_write_a_number_is_read():
    from decimal import Decimal

    found = constants("x < -500 or x-7>0 or x=.75 or x>5e6 or x > 2*3*11 or x > 1_000 or x > '42' or f(x, 9.)")
    for number in ("-500", "7", "0.75", "5000000", "66", "1000", "42", "9"):
        assert Decimal(number) in found, number
    assert constants("x varchar2(60); -- 77\n y number(10, 2)") == []
    assert constants("FOR i IN 1..3") == [1, 3] and constants("a1 = $2 and b_3") == []
    assert unread("x > 0x1F") and unread("d > 'July 4, 2031'") and not unread("d > '2031-07-04' and x > 5")


@pytest.mark.parametrize("seed", range(1, 6))
@pytest.mark.parametrize("unit", ["paymentTermDiscount", "invoiceDiscount", "currencyRound", "paymentAllocated"])
def test_every_argument_is_tried_empty(unit, seed):
    """Whether an empty amount was tried where the rule applies used to depend on chance."""
    harness = harnesses()[unit]
    names = [n for n, v in harness.variables.items() if v.nullable]
    first = next(n for n, v in harness.variables.items() if v.type == "number" and n not in names[:1])
    parsed = parse_rule({"when": f"{first} is not null", "target": "result", "expect": f"round({first}, 2)"}, harness)
    code = " ".join(f"x > {n}" for n in range(1000, 1060))  # many limits compete for the same tries
    inputs = generate(harness, [parsed.when, parsed.expect], code, TODAY, seed)
    assert [n for n in names if n != first and not any(e[n] is None and e[first] is not None for e in inputs)] == []

"""Input generation, judging, shrinking, gaps and confidence, on a small program written here."""

from datetime import date
from decimal import Decimal

import pytest

from core.confidence import confidence
from core.gaps import find_gaps
from core.harness import Harness
from core.inputs import generate
from core.judge import Outcome, Verdict, attack, parse_rule
from core.language import parse

TODAY = date(2026, 3, 1)
SOURCE = "-- 777\nIF amount > 42 THEN RETURN 1; END IF;"


def make_harness(**changes) -> Harness:
    data = {
        "unit": "demo", "description": "A made-up unit", "reset": "rollback", "tables": [], "rows": {},
        "variables": {
            "amount": {"label": "amount", "type": "number", "base": 10, "arg": "A",
                       "values": [0, 60, 70, 80, 90, 100]},
            "paid": {"label": "payment date", "type": "date", "base": "today", "nullable": True,
                     "values": ["today-1", "today+7"], "arg": "B"},
            "flag": {"label": "flag", "type": "text", "base": "N", "values": ["Y"], "arg": "C"},
        },
        "call": {"function": "demo", "args": {"A": "$amount", "B": "$paid", "C": "$flag"}},
        "observe": {"result": {"label": "the result", "type": "number", "from": "return"}},
        "smoke": {"result": 1},
    }  # fmt: skip
    return Harness.model_validate(data | changes)


HARNESS = make_harness()


def program(env, _fresh=False):
    """Returns 5 without a date. From 50, it returns the amount. Otherwise 0."""
    if env["paid"] is None:
        return Outcome("ok", {"result": Decimal(5)})
    return Outcome("ok", {"result": env["amount"] if env["amount"] >= 50 else Decimal(0)})


def test_rule(when, expect, run=program, target="result", **options) -> Verdict:
    rule = parse_rule({"when": when, "expect": expect, "target": target}, HARNESS)
    return attack(rule, HARNESS, SOURCE, TODAY, run, **options)


test_rule.__test__ = False


def test_inputs_are_ordered_repeatable_and_unique():
    trees = [parse("amount >= 50", {"amount"})]
    first, second = (generate(HARNESS, trees, SOURCE, TODAY, seed=1) for _ in range(2))
    assert first == second and len(first) <= 300
    assert first[0] == {"amount": Decimal(10), "paid": TODAY, "flag": "N"}
    assert [e["amount"] for e in first[1:4]] == [50, 49, 51]
    assert len({tuple(e.values()) for e in first}) == len(first)
    amounts = {e["amount"] for e in first}
    assert Decimal(42) in amounts and Decimal(777) not in amounts  # from the code, but not from comments
    assert None in {e["paid"] for e in first}


def test_version_1_has_no_boundaries():
    inputs = generate(HARNESS, [parse("amount >= 50", {"amount"})], SOURCE, TODAY, seed=1, targeted=False)
    assert {e["amount"] for e in inputs} == {0, 10, 60, 70, 80, 90, 100}


def test_true_rule_holds():
    verdict = test_rule("paid is not null and amount >= 50", "amount")
    assert (verdict.status, verdict.varied) == ("held", True) and verdict.applicable >= 20


def test_wrong_edge_is_found_and_shrunk():
    verdict = test_rule("paid is not null and amount > 50", "0")
    assert verdict.status == "broken"
    edge = test_rule("paid is not null and amount <= 50", "0")
    smallest = next(c for c in edge.checks if c.minimal)
    assert smallest.env == {"amount": Decimal(50), "paid": TODAY, "flag": "N"}
    assert (smallest.expected, smallest.outcome.values["result"]) == (0, 50)


def test_few_matching_inputs_are_weak():
    assert test_rule("amount == 50 and flag == 'Y' and paid == today", "50").status == "weak"


def test_different_results_for_one_input_are_unstable():
    results = iter(range(10_000))
    verdict = test_rule("true", "-1", run=lambda *_: Outcome("ok", {"result": Decimal(next(results))}))
    assert verdict.status == "unstable"


def test_an_app_error_breaks_a_value_rule_and_can_be_expected():
    def failing(*_):
        return Outcome("app_error", error=20100)

    assert test_rule("true", "0", run=failing).status == "broken"
    assert test_rule("true", "20100", run=failing, target="error").status == "held"
    assert test_rule("true", "null", run=failing, target="error").status == "broken"


def test_timeouts_are_counted_and_blame_no_rule():
    verdict = test_rule("true", "0", run=lambda *_: Outcome("timeout"))
    assert verdict.status == "weak" and verdict.timeouts == verdict.tries


@pytest.mark.parametrize(
    ("when", "expect"), [("true", "'text'"), ("true", "true"), ("true", "1 / 0"), ("flag > 1", "0")]
)
def test_rules_with_wrong_types_cannot_be_tested(when, expect):
    assert test_rule(when, expect).status == "cannot_test"


def test_tolerance():
    observe = {"result": {"label": "r", "type": "number", "from": "return", "tolerance": Decimal("0.5")}}
    harness = make_harness(observe=observe)
    rule = parse_rule({"when": "true", "expect": "1", "target": "result"}, harness)
    for actual, status in (("1.5", "held"), ("1.51", "broken")):
        out = Outcome("ok", {"result": Decimal(actual)})
        assert attack(rule, harness, SOURCE, TODAY, lambda *_, out=out: out).status == status


def test_gaps_group_what_no_rule_covers():
    inputs = generate(HARNESS, [], SOURCE, TODAY, seed=1, limit=50)
    attempts = []
    for number, env in enumerate(inputs, 1):
        outcome = program(env)
        outcome.attempt_id = number
        attempts.append((env, outcome, ()))
    gaps = find_gaps(attempts, [parse("paid is not null", {"paid"})], TODAY, HARNESS)
    assert [g.description for g in gaps] == ["When payment date is empty, the result is 5."]
    assert gaps[0].cases == sum(e["paid"] is None for e in inputs)


@pytest.mark.parametrize(
    ("status", "applicable", "varied", "repairs", "level"),
    [
        ("held", 100, True, 0, "high"), ("held", 99, True, 0, "medium"), ("held", 200, False, 0, "medium"),
        ("held", 200, True, 1, "medium"), ("held", 200, True, 2, "low"), ("weak", 19, True, 0, "low"),
        ("unstable", 50, True, 0, "low"), ("cannot_test", 0, False, 0, "low"), ("broken", 5, True, 0, None),
    ],
)  # fmt: skip
def test_confidence(status, applicable, varied, repairs, level):
    found, why = confidence(Verdict(status, "why", 300, applicable, varied=varied), repairs)
    assert found == level and bool(why) == (status != "broken")


def test_confidence_is_never_high_with_something_untested():
    solid = Verdict("held", tries=300, applicable=250, varied=True)
    assert confidence(solid, 0)[0] == "high"
    assert confidence(solid, 0, not_tested=["Payment schedules"])[0] == "medium"
    solid.unmoved = ["schedule_id"]
    level, why = confidence(solid, 0)
    assert level == "medium" and "Always the same while the condition was true: schedule_id" in why


def test_a_value_that_never_moved_is_reported():
    harness = make_harness(
        variables={
            "amount": {"label": "a", "type": "number", "base": 1, "values": list(range(2, 40)), "arg": "A"},
            "flag": {"label": "f", "type": "text", "base": "N", "values": ["N"], "arg": "B"},
        },
        call={"function": "demo", "args": {"A": "$amount", "B": "$flag"}},
    )
    rule = parse_rule({"when": "amount > 0", "expect": "1", "target": "result"}, harness)
    verdict = attack(rule, harness, SOURCE, TODAY, lambda *_: Outcome("ok", {"result": Decimal(1)}))
    assert (verdict.status, verdict.unmoved) == ("held", ["flag"])


def test_a_break_that_needs_four_values_at_once_is_found():
    """The shape of the payment schedule in invoiceDiscount. Single changes and pairs never reach it."""
    letters = "abcdefgh"
    harness = make_harness(
        variables={n: {"label": n, "type": "number", "base": 0, "values": [1, 2, 3], "arg": n} for n in letters},
        call={"function": "demo", "args": {n: f"${n}" for n in letters}},
    )

    def hidden(env, _fresh=False):
        special = env["a"] == 1 and env["b"] == 2 and env["c"] == 3 and env["d"] > 0
        return Outcome("ok", {"result": Decimal(special)})

    rule = parse_rule({"when": "a == 1", "expect": "0", "target": "result"}, harness)
    assert attack(rule, harness, "", TODAY, hidden).status == "broken"
    assert attack(rule, harness, "", TODAY, hidden, targeted=False).status == "held"


def test_narrow_conditions_are_reached():
    verdict = test_rule("flag == 'Y' and amount == 60 and paid is not null and paid < today", "amount")
    assert verdict.applicable >= 1 and all(check.match for check in verdict.checks)


def test_amounts_close_to_zero_are_tried():
    harness = make_harness(
        variables={n: {"label": n, "type": "number", "base": 7 + i, "values": [100 * i, 31], "arg": n}
                   for i, n in enumerate("ab")},
        call={"function": "demo", "args": {"a": "$a", "b": "$b"}},
    )  # fmt: skip

    def tidies_up(env, _fresh=False):
        left = env["a"] - env["b"]
        return Outcome("ok", {"result": Decimal(0) if abs(left) < Decimal("0.00999") else round(left, 2)})

    rule = parse_rule({"when": "true", "expect": "round(a - b, 2)", "target": "result"}, harness)
    assert attack(rule, harness, "", TODAY, tidies_up).status == "broken"


@pytest.mark.parametrize(
    "change",
    [{"smoke": {}}, {"call": {"function": "demo", "args": {"A": "$amount"}}}, {"reset": "maybe"}, {"extra": 1}],
)
def test_bad_harness_files_are_refused(change):
    with pytest.raises(ValueError):
        make_harness(**change)

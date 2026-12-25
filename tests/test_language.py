"""The rule language: values, limits and everything it must refuse."""

import json
from datetime import date
from decimal import Decimal

import pytest

from core.language import CannotTest, evaluate, parse
from core.sources import ROOT
from core.values import from_json

NAMES = {"a", "b", "d", "t"}
CASES = [json.loads(x) for x in (ROOT / "evals/language_cases.jsonl").read_text(encoding="utf-8").splitlines()]


def value(text, **env):
    return evaluate(parse(text, NAMES), {n: env.get(n) for n in NAMES})


@pytest.mark.parametrize("case", CASES, ids=[c["id"] for c in CASES])
def test_saved_cases(case):
    assert evaluate(parse(case["expr"], set()), {}) == from_json(case["expected"])


@pytest.mark.parametrize("text", ["__import__('os')", "a ** 2", "a.b(1)", "a; b", "lambda: 1", "foo(1)", "", "a <"])
def test_other_code_is_refused(text):
    with pytest.raises(CannotTest):
        parse(text, NAMES)


@pytest.mark.parametrize(
    ("text", "reason"),
    [
        ("a + " * 200 + "a", "500 characters"),
        ("+".join(["a"] * 70), "60 nodes"),
        ("-" * 9 + "a", "8 levels"),
        ("c == 1", "unknown name: c"),
        ("abs(a, b)", "abs got 2 arguments"),
    ],
)
def test_limits(text, reason):
    with pytest.raises(CannotTest, match=reason):
        parse(text, NAMES)


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("a + 1", None), ("a == a", False), ("a != 1", False), ("not (a == 1)", True), ("a is null", True),
        ("a is not null", False), ("'' is null", True), ("a in (1, 2)", False), ("concat('x', a)", "x"),
        ("coalesce(a, 5)", Decimal(5)), ("a == 1 or true", True), ("a == 1 and true", False),
    ],
)  # fmt: skip
def test_empty_values(text, expected):
    assert value(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("round(2.5)", 3), ("round(-2.5)", -3), ("round(1.005, 2)", Decimal("1.01")), ("round(1250, -2)", 1300),
        ("floor(-1.5)", -2), ("min(3, 1, 2)", 1), ("max(3, 1, 2)", 3), ("0.1 + 0.2 == 0.3", True),
        ("if(true, 1, 1 / 0)", 1), ("-a * 2", None),
    ],
)  # fmt: skip
def test_numbers(text, expected):
    assert value(text) == expected


def test_month_ends_follow_oracle():
    assert value("add_months(date'2026-01-31', 1)") == date(2026, 2, 28)
    assert value("add_months(date'2026-02-28', 1)") == date(2026, 3, 31)
    assert value("add_months(date'2028-01-30', 1)") == date(2028, 2, 29)
    assert value("days_between(date'2026-01-01', date'2026-01-31')") == 30


@pytest.mark.parametrize(
    "text", ["1 / 0", "a + 't'", "d + 1", "d < 3", "abs('x')", "date'2026-02-30'", "add_days(d, 0.5)", "round(1e, 2)"]
)
def test_wrong_types_cannot_be_tested(text):
    with pytest.raises(CannotTest):
        value(text, a=Decimal(1), d=date(2026, 1, 1))

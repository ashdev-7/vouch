"""The scoring of the false comments, without an AI."""

import pytest

from ai.schemas import RuleOut
from core.harness import harnesses
from evals.false_comments import cases, judge, plant


@pytest.mark.parametrize(
    ("when", "expect", "verdict"),
    [("true", "amount1 + amount2", "right"), ("true", "amount1 + amount2 + discount1", "misled"),
     ("true", "7", "other"), ("charge_id > 0", "pay_amount", "silent"), ("nonsense", "1", "silent")],
)  # fmt: skip
def test_verdicts(when, expect, verdict):
    case = next(c for c in cases() if c["id"] == "F08")
    rule = RuleOut(title="t", kind="calculation", when=when, target="result", expect=expect, cites=[])
    assert judge([rule], case, harnesses()["paymentAllocated"])[0] == verdict


def test_the_comment_goes_above_its_line():
    case = {"id": "X", "before": "IF a", "comment": "-- lie"}
    assert plant("BEGIN\n  IF a THEN\nEND;\n", case) == "BEGIN\n  -- lie\n  IF a THEN\nEND;\n"
    with pytest.raises(ValueError, match="0 times"):
        plant("BEGIN\n", case)

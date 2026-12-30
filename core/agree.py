"""What the old program did with one input, and whether a rule agrees with it (PRD 11.3)."""

from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from core.harness import Harness
from core.language import CannotTest

NO_NUMBER = 0  # an error from a database that does not give Oracle's error numbers


class NoAnswer(CannotTest):
    """The rule is fine, but this test database cannot answer it."""


@dataclass
class Outcome:
    """What the old program did with one input."""

    kind: str  # ok, app_error, env_error or timeout
    values: dict = field(default_factory=dict)  # observed name -> value
    error: int | None = None  # Oracle error number
    detail: str = ""
    attempt_id: int | None = None
    duration_ms: int = 0

    def same_as(self, other: "Outcome") -> bool:
        return (self.kind, self.values, self.error) == (other.kind, other.values, other.error)


def same_result(one: Outcome, two: Outcome, target: str) -> bool:
    if target == "error" or "ok" not in (one.kind, two.kind):
        return one.error == two.error
    return one.kind == two.kind and one.values[target] == two.values[target]


def agrees(expected, outcome: Outcome, target: str, harness: Harness) -> bool:
    if target == "error":
        if expected is not None and (isinstance(expected, bool) or not isinstance(expected, Decimal)):
            raise CannotTest("the rule does not give an error number")
        if expected is not None and outcome.error == NO_NUMBER:
            raise NoAnswer("this test database does not give Oracle's error numbers")
        if expected is None or outcome.error is None:
            return expected is None and outcome.error is None
        return abs(expected) == abs(outcome.error)  # the code raises -20100, and the driver reports 20100
    if outcome.kind != "ok":
        return False
    actual = outcome.values[target]
    if expected is None or actual is None:
        return expected is None and actual is None
    if isinstance(actual, datetime):
        raise CannotTest("the result has a time of day, and rules can only name a day")
    kind = harness.observe[target].type
    wanted = {"number": Decimal, "date": date, "text": str}[kind]
    if isinstance(expected, bool) or not isinstance(expected, wanted):
        raise CannotTest(f"the rule does not give a {kind}")
    if kind == "number":
        return abs(expected - actual) <= harness.observe[target].tolerance
    return expected == actual

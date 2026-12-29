"""Decide if a rule and the old program agree (PRD 11.3 to 11.5)."""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal

from lark import Tree

from core.domain import domain_of
from core.harness import Harness, base_case
from core.inputs import LIMIT, generate
from core.language import CannotTest, evaluate, parse, variables
from core.seen import picks, seen

ENOUGH = 20
NO_NUMBER = 0  # an error from a database that does not give Oracle's error numbers


class NoAnswer(CannotTest):
    """The rule is fine, but this test database cannot answer it."""


class SandboxFault(Exception):
    """Our test database is at fault. The unit stops, and no rule is blamed for it."""


class DayChanged(Exception):
    """Midnight passed. The step is repeated with the new date."""


class ResetMismatch(SandboxFault):
    """The tables are not what they were before. Nothing after this can be trusted."""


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


@dataclass
class Check:
    """One input that the rule applied to."""

    env: dict
    outcome: Outcome
    expected: object
    match: bool
    minimal: bool = False


@dataclass
class Verdict:
    status: str  # held, weak, broken, unstable or cannot_test
    reason: str = ""
    tries: int = 0
    applicable: int = 0
    checks: list[Check] = field(default_factory=list)
    varied: bool = False  # every variable in `when` took more than one value among the inputs tried
    unmoved: list[str] = field(default_factory=list)  # not in `when`, but had one value in all matching inputs
    timeouts: int = 0  # inputs that ran out of time, so they say nothing about the rule
    domain: dict[str, str] = field(default_factory=dict)  # core/domain.py: where the rule was tested
    blocked: bool = False  # the test database is the reason that there is no answer


@dataclass
class ParsedRule:
    when: Tree
    target: str
    expect: Tree


Run = Callable[[dict, bool], Outcome]  # (input, fresh) -> outcome. fresh skips the cache


def parse_rule(rule: dict, harness: Harness) -> ParsedRule:
    """Raises CannotTest if the rule uses anything the harness does not declare."""
    if rule["target"] != "error" and rule["target"] not in harness.observe:
        raise CannotTest(f"unknown target: {rule['target']}")
    names = set(harness.variables) | {"today"}
    return ParsedRule(parse(rule["when"], names), rule["target"], parse(rule["expect"], names))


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


def judge(rule: ParsedRule, inputs: list[dict], today: date, harness: Harness, run: Run) -> Verdict:
    """Try the inputs in order. Stop at the first break that shows up three times in a row."""
    verdict = Verdict("held", tries=len(inputs))

    def check(env: dict, fresh: bool = False) -> Check | None:
        """None if the rule does not apply, or if the program ran out of time."""
        full = seen(harness, env) | {"today": today}
        if evaluate(rule.when, full) is not True:
            return None
        expected = evaluate(rule.expect, full)
        outcome = run(env, fresh)
        if outcome.kind == "timeout":
            verdict.timeouts += 1
            return None
        return Check(env, outcome, expected, agrees(expected, outcome, rule.target, harness))

    try:
        for tried, env in enumerate(inputs, 1):
            result = check(env)
            if result is None:
                continue
            verdict.applicable += 1
            verdict.checks.append(result)
            if result.match:
                continue
            verdict.tries = tried
            repeats = [run(env, True) for _ in range(2)]
            if any(outcome.kind == "timeout" for outcome in repeats):
                verdict.status = "unstable"
                verdict.reason = "The program ran out of time when a break was checked again"
                verdict.blocked = True
                return verdict
            if not all(outcome.same_as(result.outcome) for outcome in repeats):
                verdict.status = "unstable"
                verdict.reason = "The program gave different results for the same input"
                return verdict
            verdict.status = "broken"
            smallest = shrink(result, base_case(harness, today), check)
            if smallest is not result:
                verdict.checks.append(smallest)
            smallest.minimal = True
            return verdict
    except CannotTest as error:
        return Verdict("cannot_test", reason=str(error), blocked=isinstance(error, NoAnswer))
    verdict.varied = all(len({env[n] for env in inputs}) > 1 for n in variables(rule.when) - {"today"})
    verdict.domain = domain_of(harness, [check.env for check in verdict.checks])
    named = variables(rule.when)
    # A rule about a column of a record applies only if the record exists, so the number that picks it cannot vary.
    named = named.union(*(picks(harness.variables[name]) for name in named & set(harness.variables)))
    free = [name for name in harness.variables if name not in named]
    verdict.unmoved = [n for n in free if len({c.env[n] for c in verdict.checks}) == 1]
    if verdict.applicable < ENOUGH:
        verdict.status = "weak"
        verdict.reason = f"Only {verdict.applicable} of {len(inputs)} inputs matched the rule's condition"
        verdict.blocked = verdict.timeouts > 0
    return verdict


def attack(
    rule: ParsedRule,
    harness: Harness,
    source: str,
    today: date,
    run: Run,
    seed: int = 1,
    limit: int = LIMIT,
    targeted: bool = True,
) -> Verdict:
    """Generate inputs for one rule and judge it. targeted=False is version V1 in the evals."""
    inputs = generate(harness, [rule.when, rule.expect], source, today, seed, limit, targeted)
    return judge(rule, inputs, today, harness, run)


def shrink(failing: Check, base: dict, check: Callable[[dict], Check | None]) -> Check:
    """Put changed values back to normal, one at a time, while the rule still applies and still fails."""
    changed = True
    while changed:
        changed = False
        for name, normal in base.items():
            if failing.env[name] == normal:
                continue
            try:
                candidate = check(failing.env | {name: normal})
            except CannotTest:  # the rule has no value here. That must not hide the break that was found
                continue
            if candidate is not None and not candidate.match:
                failing, changed = candidate, True
    return failing


def differences(env: dict, base: dict) -> dict:
    return {name: value for name, value in env.items() if value != base[name]}

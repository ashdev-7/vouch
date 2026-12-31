"""Decide if a rule and the old program agree (PRD 11.3 to 11.5)."""

import time
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass, field
from datetime import date
from functools import partial
from itertools import chain

from lark import Tree

from core.agree import NO_NUMBER, NoAnswer, Outcome, agrees, same_result  # noqa: F401 (others import them here)
from core.clock import with_a_time
from core.deep import deeper, other_value
from core.domain import domain_of
from core.harness import Harness, base_case
from core.inputs import LIMIT, generate
from core.language import CannotTest, evaluate, parse, unaffected_by, variables
from core.retell import retell
from core.seen import picks, seen

ENOUGH = 20


class SandboxFault(Exception):
    """Our test database is at fault. The unit stops, and no rule is blamed for it."""


class DayChanged(Exception):
    """Midnight passed. The step is repeated with the new date."""


class ResetMismatch(SandboxFault):
    """The tables are not what they were before. Nothing after this can be trusted."""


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
    more: list[dict] = field(default_factory=list)  # matching inputs of the second round (core/deep.py). All agreed
    cut: bool = False  # the second round ran out of time
    clock: str | None = None  # core/clock.py: "" if a time of day changed nothing, else an example. None: not tried
    retold: dict[str, str] = field(default_factory=dict)  # core/retell.py: limit -> "" if right, or an example

    def matching(self) -> list[dict]:
        """Every input that the rule applied to."""
        return [check.env for check in self.checks] + self.more


@dataclass
class ParsedRule:
    when: Tree
    target: str
    expect: Tree
    inert: str | None = None  # the rule gives no value: it says that this variable changes nothing

    def trees(self) -> list[Tree]:
        """What the inputs should aim at."""
        return [self.when] if self.inert else [self.when, self.expect]


Run = Callable[[dict, bool], Outcome]  # (input, fresh) -> outcome. fresh skips the cache and stores nothing
More = Callable[[list[dict]], Iterable[dict]]
SECONDS = 90  # for the second round of one rule. A small server gets less done, and then says so


def parse_rule(rule: dict, harness: Harness) -> ParsedRule:
    """Raises CannotTest if the rule uses anything the harness does not declare."""
    if rule["target"] != "error" and rule["target"] not in harness.observe:
        raise CannotTest(f"unknown target: {rule['target']}")
    names = set(harness.variables) | {"today"}
    when, expect = parse(rule["when"], names), parse(rule["expect"], names)
    inert = unaffected_by(expect)
    nested = [node for tree in (when, expect) for node in tree.iter_subtrees() if unaffected_by(node) is not None]
    if nested != ([expect] if inert is not None else []):
        raise CannotTest("unaffected_by(...) can only be the whole expected value")
    if inert is not None and inert not in harness.variables:
        raise CannotTest("unaffected_by(...) needs the name of one variable")
    if inert in variables(when):
        raise CannotTest(f"the condition already depends on {inert}, so it cannot be changed alone")
    return ParsedRule(when, rule["target"], expect, inert)


def judge(
    rule: ParsedRule, inputs: list[dict], today: date, harness: Harness, run: Run, more: More | None = None
) -> Verdict:
    """Try the inputs in order. Stop at the first break that shows up three times in a row.

    more: gets the matching inputs and gives a second round. Those runs are not stored, unless one breaks the rule."""
    verdict = Verdict("held", tries=len(inputs))

    def check(env: dict, fresh: bool = False) -> Check | None:
        """None if the rule does not apply, or if the program ran out of time."""
        full = seen(harness, env) | {"today": today}
        if evaluate(rule.when, full) is not True:
            return None
        outcome = run(env, fresh)
        twin = outcome
        if rule.inert:
            other = env | {rule.inert: other_value(harness, rule.inert, env, today)}
            if other == env or evaluate(rule.when, seen(harness, other) | {"today": today}) is not True:
                return None
            twin = run(other, fresh)
        if "timeout" in (outcome.kind, twin.kind):
            verdict.timeouts += 1
            return None
        if rule.inert:
            return Check(env, outcome, twin.values.get(rule.target), same_result(outcome, twin, rule.target))
        expected = evaluate(rule.expect, full)
        return Check(env, outcome, expected, agrees(expected, outcome, rule.target, harness))

    def second_round() -> Iterator[dict]:
        used, end = {tuple(env.values()) for env in inputs}, time.monotonic() + SECONDS
        for env in more(verdict.matching()) if more and verdict.applicable else ():
            if time.monotonic() > end:
                verdict.cut = True
                return
            if (key := tuple(env.values())) not in used:
                used.add(key)
                verdict.tries += 1
                yield env

    try:
        for tried, env in enumerate(chain(inputs, second_round()), 1):
            stored = tried <= len(inputs)
            result = check(env, fresh=not stored)
            if result is None:
                continue
            verdict.applicable += 1
            if result.match and not stored:
                verdict.more.append(env)
                continue
            if not stored:
                again, result = result, check(env)  # now it is kept, because it is evidence
                if result is None or result.match != again.match:
                    verdict.status = "unstable"
                    verdict.reason = "The program gave different results for the same input"
                    return verdict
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
    matching = verdict.matching()
    verdict.varied = all(
        len({env[n] for env in [*inputs, *verdict.more]}) > 1 for n in variables(rule.when) - {"today"}
    )
    verdict.domain = domain_of(harness, matching)
    named = variables(rule.when)
    # A rule about a column of a record applies only if the record exists, so the number that picks it cannot vary.
    named = named.union(*(picks(harness.variables[name]) for name in named & set(harness.variables)))
    free = [name for name in harness.variables if name not in named]
    verdict.unmoved = [n for n in free if len({env[n] for env in matching}) == 1]
    if verdict.applicable < ENOUGH:
        verdict.status = "weak"
        verdict.reason = f"Only {verdict.applicable} of {verdict.tries} inputs matched the rule's condition"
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
    trees = rule.trees()
    inputs = generate(harness, trees, source, today, seed, limit, targeted)
    more = partial(deeper, trees, harness, source, today, seed) if targeted else None
    verdict = judge(rule, inputs, today, harness, run, more)
    if verdict.status == "held" and targeted:
        verdict.clock = with_a_time(rule, harness, today, run, verdict.matching())
        verdict.retold = retell(rule, harness, today, run, verdict.matching())
    return verdict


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

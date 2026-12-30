"""Find behaviour that no surviving rule covers (PRD 11.6)."""

from dataclasses import dataclass
from datetime import date

from lark import Tree

from core.harness import Harness, base_case
from core.judge import NO_NUMBER, Outcome, ParsedRule, differences
from core.language import CannotTest, evaluate
from core.seen import seen
from core.values import show

MAX_GAPS = 5


@dataclass
class Gap:
    attempt_id: int
    description: str
    cases: int


def applies(when: Tree, env: dict, today: date) -> bool:
    try:
        return evaluate(when, env | {"today": today}) is True
    except CannotTest:
        return False


def find_gaps(
    attempts: list[tuple[dict, Outcome, tuple]], rules: list[ParsedRule], today: date, harness: Harness
) -> list[Gap]:
    """attempts: (input, outcome, code blocks that ran). rules: every held or weak rule.

    A rule covers only the value that it is about. "Always, no error" is true and explains nothing else.
    A rule that says "no effect" does not say what the result is.
    """
    groups: dict[tuple, list[tuple[dict, Outcome]]] = {}
    for env, outcome, blocks in attempts:
        if outcome.kind not in ("ok", "app_error"):
            continue
        explained = {rule.target for rule in rules if not rule.inert and applies(rule.when, seen(harness, env), today)}
        wanted = ("error",) if outcome.kind == "app_error" else tuple(harness.observe)
        if left := tuple(name for name in wanted if name not in explained):
            groups.setdefault((left, blocks or shape(outcome, left)), []).append((env, outcome))
    base, found = base_case(harness, today), []
    for (left, _), members in sorted(groups.items(), key=lambda group: len(group[1]), reverse=True)[:MAX_GAPS]:
        env, outcome = min(members, key=lambda member: len(differences(member[0], base)))
        found.append(Gap(outcome.attempt_id, describe(env, outcome, base, harness, left), len(members)))
    return found


def shape(outcome: Outcome, names: tuple) -> tuple:
    """Rough kind of result, used when code coverage is not available."""

    def rough(value) -> str:
        if value is None:
            return "empty"
        if hasattr(value, "is_signed"):
            return "zero" if value == 0 else "negative" if value < 0 else "positive"
        return "value"

    return (outcome.error, *(rough(outcome.values.get(name)) for name in names))


def describe(env: dict, outcome: Outcome, base: dict, harness: Harness, names: tuple) -> str:
    changed = [f"{harness.variables[n].label} is {show(v)}" for n, v in differences(env, base).items()]
    start = "In the normal case" if not changed else "When " + " and ".join(changed)
    if outcome.kind == "app_error":
        which = "an error" if outcome.error == NO_NUMBER else f"error {outcome.error}"
        return f"{start}, the program stops with {which}."
    results = [f"{harness.observe[n].label} is {show(outcome.values[n])}" for n in names]
    return f"{start}, {' and '.join(results)}."

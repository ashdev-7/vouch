"""Find behaviour that no surviving rule covers (PRD 11.6)."""

from dataclasses import dataclass
from datetime import date

from lark import Tree

from core.harness import Harness, base_case
from core.judge import NO_NUMBER, Outcome, differences
from core.language import CannotTest, evaluate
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
    attempts: list[tuple[dict, Outcome, tuple]], conditions: list[Tree], today: date, harness: Harness
) -> list[Gap]:
    """attempts: (input, outcome, code blocks that ran). conditions: `when` of every held or weak rule."""
    groups: dict[tuple, list[tuple[dict, Outcome]]] = {}
    for env, outcome, blocks in attempts:
        if outcome.kind in ("ok", "app_error") and not any(applies(w, env, today) for w in conditions):
            groups.setdefault(blocks or shape(outcome), []).append((env, outcome))
    base, found = base_case(harness, today), []
    for members in sorted(groups.values(), key=len, reverse=True)[:MAX_GAPS]:
        env, outcome = min(members, key=lambda member: len(differences(member[0], base)))
        found.append(Gap(outcome.attempt_id, describe(env, outcome, base, harness), len(members)))
    return found


def shape(outcome: Outcome) -> tuple:
    """Rough kind of result, used when code coverage is not available."""

    def rough(value) -> str:
        if value is None:
            return "empty"
        if hasattr(value, "is_signed"):
            return "zero" if value == 0 else "negative" if value < 0 else "positive"
        return "value"

    return (outcome.error, *(rough(value) for value in outcome.values.values()))


def describe(env: dict, outcome: Outcome, base: dict, harness: Harness) -> str:
    changed = [f"{harness.variables[n].label} is {show(v)}" for n, v in differences(env, base).items()]
    start = "In the normal case" if not changed else "When " + " and ".join(changed)
    if outcome.kind == "app_error":
        which = "an error" if outcome.error == NO_NUMBER else f"error {outcome.error}"
        return f"{start}, the program stops with {which}."
    results = [f"{harness.observe[n].label} is {show(v)}" for n, v in outcome.values.items()]
    return f"{start}, {' and '.join(results)}."

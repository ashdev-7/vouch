"""Rules name days, but a real column can hold an hour. Does the hour change the answer?

A rule must be right in both ways of reading it. As a person reads it, "15 January" is the whole day. Read exactly,
a rule that gives back a date gives its hour too, so it is wrong if the program cuts the hour off.
"""

from collections.abc import Callable
from datetime import date, datetime, time

from core.agree import Outcome, agrees
from core.harness import Harness
from core.language import evaluate
from core.seen import seen
from core.values import show, tidy

HOURS = (time(0, 0, 1), time(13, 30), time(23, 59, 59))
CLOCK_SAMPLE = 40  # inputs that get a time of day, for each date


def with_a_time(rule, harness: Harness, today: date, run: Callable, matching: list[dict]) -> str | None:
    """ "" if the rule was always right, an example if it was not, and None if nothing could be tried."""
    tried = 0
    for name in [name for name, variable in harness.variables.items() if variable.type == "date" and not rule.inert]:
        usable = [env for env in matching if env[name] is not None]
        for env in usable[:: max(1, len(usable) // CLOCK_SAMPLE)][:CLOCK_SAMPLE]:
            for hour in HOURS:
                moment, tried = env | {name: datetime.combine(env[name], hour)}, tried + 1
                outcome = run(moment, True)
                if outcome.kind == "timeout":
                    return None
                if wrong := difference(rule, harness, today, env, moment, outcome):
                    return f"{harness.variables[name].label} {show(moment[name])}: {wrong}"
    return "" if tried else None


def difference(rule, harness: Harness, today: date, env: dict, moment: dict, outcome: Outcome) -> str | None:
    """env: the input without the hour, which the rule applies to. moment: the same input with it."""
    actual = outcome.values.get(rule.target)
    got = show(actual) if outcome.kind == "ok" else "an error"
    in_days = Outcome(outcome.kind, outcome.values | {rule.target: whole_day(actual)}, outcome.error)
    said = evaluate(rule.expect, seen(harness, env) | {"today": today})
    if not agrees(said, in_days, rule.target, harness):
        return f"the rule says {show(said)}, the program {got}"
    exact = seen(harness, moment) | {"today": today}
    if evaluate(rule.when, exact) is not True:
        return None
    said = tidy(evaluate(rule.expect, exact))
    if isinstance(said, datetime) or isinstance(actual, datetime):
        same = said == actual
    else:
        same = agrees(said, outcome, rule.target, harness)
    return None if same else f"read exactly, the rule says {show(said)}, the program {got}"


def whole_day(value):
    return value.date() if isinstance(value, datetime) else value

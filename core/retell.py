"""Is a rule still right if the same facts are written down in another way?

One payment of 100 can be stored as two allocations of 60 and 40. A rule about "the allocated amount" has to give the
same answer for both. The harness file says how to retell an input, and its spare rows hold what is added.
"""

from collections.abc import Callable
from datetime import date

from core.agree import agrees, same_result
from core.deep import other_value
from core.harness import Harness
from core.language import evaluate, parse
from core.seen import seen
from core.values import show

SAMPLE = 120  # inputs for each way of telling. A rounding error of one cent shows up in only some of them


def retell(rule, harness: Harness, today: date, run: Callable, matching: list[dict]) -> dict[str, str]:
    """For each limit that was tried: "" if the rule was always right, else an example."""
    found, names = {}, set(harness.variables)
    for limit in harness.not_tested:
        for way in limit.retold:
            applies = parse(f"({limit.matters_if}) and ({way.when})", names)
            changes = {name: parse(text, names) for name, text in way.set.items()}
            usable = [env for env in matching if evaluate(applies, seen(harness, env)) is True]
            for env in usable[:: max(1, len(usable) // SAMPLE)][:SAMPLE]:
                wrong = _difference(rule, harness, today, run, env, changes)
                if wrong is None:
                    found.pop(limit.about, None)  # it ran out of time, so nothing was shown
                    break
                found[limit.about] = found.get(limit.about) or (wrong and f"{way.says}: {wrong}")
                if wrong:
                    break
            else:
                continue
            break
    return found


def _difference(rule, harness: Harness, today: date, run: Callable, env: dict, changes: dict) -> str | None:
    """What went wrong, "" if nothing did, None after a timeout. The rule reads the input as it was told first."""

    def told_again(env: dict):
        return run(env | {name: evaluate(tree, env) for name, tree in changes.items()}, True)

    outcome = told_again(env)
    if outcome.kind == "timeout":
        return None
    if rule.inert:
        other = env | {rule.inert: other_value(harness, rule.inert, env, today)}
        if other == env or evaluate(rule.when, seen(harness, other) | {"today": today}) is not True:
            return ""
        twin = told_again(other)
        if twin.kind == "timeout":
            return None
        return "" if same_result(outcome, twin, rule.target) else f"{harness.variables[rule.inert].label} matters"
    said = evaluate(rule.expect, seen(harness, env) | {"today": today})
    if agrees(said, outcome, rule.target, harness):
        return ""
    got = outcome.error if rule.target == "error" else outcome.values.get(rule.target)
    return f"the rule says {show(said)}, the program {show(got) if outcome.kind == 'ok' else 'an error'}"

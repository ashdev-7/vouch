"""An AI agent that finds out what the old program does, by running it.

Each turn it either tries inputs of its own choice, answers with a rule, or gives up. Our code runs the inputs and
says what came out. Limits: a fixed number of turns, only values for the variables a person declared, never SQL.
It does not judge itself: an answer must fit every result seen so far, and is then attacked with new inputs.
"""

from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date
from decimal import InvalidOperation

from ai.client import AiClient, AiError
from ai.extract import escape, problem_with, unit_text
from ai.repair import only_dodges, repair
from ai.schemas import Change, RuleOut, StepOut
from core.harness import Harness, base_case, fits_column
from core.judge import NO_NUMBER, Outcome, ParsedRule, agrees, differences, parse_rule, same_result
from core.language import CannotTest, evaluate
from core.seen import seen
from core.values import plain, read_text, show

MODEL, PROMPT = "claude-sonnet-5-6", "investigate-v2"
MAX_TURNS, MAX_INPUTS, MAX_SHOWN = 6, 5, 3


@dataclass
class Program:
    """The old program, as far as the agent may touch it."""

    harness: Harness
    source: str
    today: date
    run: Callable[[dict], Outcome]
    history: list[tuple[dict, Outcome]] = field(default_factory=list)  # every result known for this unit today


@dataclass
class Found:
    rule: RuleOut | None
    reason: str
    steps: list[dict] = field(default_factory=list)  # {turn, action, why, seen}


def broken_rule(rule: dict, cases: list[dict]) -> str:
    """The task when a rule was wrong. cases: [{input, expected, actual}], the simplest first."""
    shown = [
        f"Input: {', '.join(f'{name} = {show(value)}' for name, value in case['input'].items())}\n"
        f"The rule expected: {case['expected']}\nThe program gave: {case['actual']}"
        for case in cases[:MAX_SHOWN]
    ]
    lines = [f"{part}: {rule[key]}" for part, key in
             (("title", "title"), ("when", "when_expr"), ("target", "target"), ("expect", "expect_expr"))]  # fmt: skip
    task = "This rule is wrong. Find out what the program does, and correct the rule."
    return "\n".join(
        [task, "<rule>", escape("\n".join(lines)), "</rule>",
         "<failing_cases>", escape("\n\n".join(shown)), "</failing_cases>"]
    )  # fmt: skip


def unexplained(description: str) -> str:
    return (
        "No rule covers this behaviour. Find out when it happens, and write the rule for it.\n"
        f"<behaviour>\n{escape(description)}\n</behaviour>"
    )


def correct(ai: AiClient, program: Program, rule: dict, cases: list[dict], run_id=None) -> Found:
    """Ask once, which is cheap and often enough. If that answer is refused, or if this rule is already a correction
    that broke, let the agent investigate. evals/agent_trial.py compares this with doing only one of the two."""
    steps, task = [], broken_rule(rule, cases)
    if rule["version"] == 1:
        try:
            answer = repair(ai, program.harness, program.source, rule, cases, run_id)
        except AiError as error:
            return Found(None, str(error), [{"turn": 0, "action": "stopped", "why": "", "seen": str(error)}])
        first = None if answer.drop else answer.rule
        problem = objection(first, cases, program, must_apply=False, old_when=rule["when_expr"])
        seen = problem or "It does not contradict any result seen so far."
        steps.append({"turn": 0, "action": "answer" if first else "give_up", "why": answer.reason[:500], "seen": seen})
        if problem is None:
            return Found(first, answer.reason, steps)
        if first:
            task += f"\nThis answer was refused already: when {escape(first.when)} expect {escape(first.expect)}\n"
            task += escape(problem)
    found = investigate(ai, program, task, cases, run_id, rule["id"], old_when=rule["when_expr"])
    return Found(found.rule, found.reason, steps + found.steps)


def investigate(
    ai: AiClient,
    program: Program,
    task: str,
    cases: list[dict],
    run_id=None,
    rule_id=None,
    model: str = MODEL,
    old_when: str = "",
) -> Found:
    base = base_case(program.harness, program.today)
    normal = ", ".join(f"{name} = {plain(value)}" for name, value in base.items())
    start = f"{task}\n<normal_case>\ntoday = {program.today}, {escape(normal)}\n</normal_case>"
    known, log, steps = unit_text(program.harness, program.source), [], []

    def done(rule: RuleOut | None, reason: str) -> Found:
        return Found(rule, reason, steps)

    for turn in range(1, MAX_TURNS + 1):
        left = MAX_TURNS - turn
        note = f"Turns left after this one: {left}." + ("" if left else " Answer or give up now.")
        try:
            step = ai.ask(
                "investigate", model, PROMPT, "\n".join([start, *log, note]), StepOut, run_id, rule_id, stable=known
            )
        except AiError as error:
            steps.append({"turn": turn, "action": "stopped", "why": "", "seen": str(error)})
            return done(None, f"The investigation stopped: {error}")
        accepted = False
        if step.action == "give_up":
            seen = "It gave up."
        elif step.action == "run":
            seen = "\n".join(experiment(program, changes, base) for changes in step.inputs[:MAX_INPUTS])
            seen = seen or "You gave no inputs."
        else:
            problem = objection(step.rule, cases, program, old_when=old_when)
            accepted, seen = problem is None, problem or "It fits every result seen so far."
        steps.append({"turn": turn, "action": step.action, "why": step.why[:500], "seen": seen})
        if accepted:
            return done(step.rule, step.why)
        if step.action == "give_up":
            return done(None, step.why)
        did = step.action if step.rule is None else f"answer: when {step.rule.when} expect {step.rule.expect}"
        log.append(f'<turn number="{turn}">\n{escape(f"You: {step.why} ({did})")}\n{escape(seen)}\n</turn>')
    return done(None, f"No rule was found in {MAX_TURNS} turns")


def experiment(program: Program, changes: list[Change], base: dict) -> str:
    """Run one input the agent chose. A value that is not allowed is refused in words, and never reaches a database."""
    env = dict(base)
    try:
        for change in changes:
            env[change.name] = read_value(program.harness, change)
    except ValueError as error:
        return f"Refused: {error}"
    outcome = program.run(env)
    program.history.append((env, outcome))
    return f"{inputs(env, base)} -> {result(outcome)}"


def read_value(harness: Harness, change: Change):
    variable, text = harness.variables.get(change.name), change.value
    if variable is None:
        raise ValueError(f"{change.name[:40]} is not one of VARIABLES")
    if text is None:
        if not variable.nullable:
            raise ValueError(f"{change.name} cannot be null")
        return None
    try:
        value = read_text(text, variable.type)
    except (InvalidOperation, ValueError):
        raise ValueError(f"{text[:40]} is not a sensible {variable.type}") from None
    if not fits_column(variable, value):
        raise ValueError(f"{text[:40]} does not fit {change.name}")
    return value


def objection(
    rule: RuleOut | None, cases: list[dict], program: Program, must_apply: bool = True, old_when: str = ""
) -> str | None:
    """Why this answer is refused, or None. The results that are already known cost nothing to compare.

    must_apply: the agent can run an input that meets its condition, so it has to. One question cannot."""
    if rule is None:
        return "You gave no rule."
    if problem := problem_with(rule, program.harness, program.source):
        return f"Refused: {problem}"
    if only_dodges(rule, cases, program.harness, program.source, old_when):
        return "Refused: this only avoids the failing example. Explain the behaviour."
    parsed, wrong, applied = parse_rule(rule.model_dump(), program.harness), [], 0
    if parsed.inert:
        return contradicted(parsed, program)
    base = base_case(program.harness, program.today)
    try:
        for env, outcome in program.history:
            full = seen(program.harness, env) | {"today": program.today}
            if outcome.kind not in ("ok", "app_error") or evaluate(parsed.when, full) is not True:
                continue
            applied += 1
            expected = evaluate(parsed.expect, full)
            if not agrees(expected, outcome, rule.target, program.harness):
                wrong.append((env, outcome, expected))
    except CannotTest as error:
        return f"Refused: {error}"
    if not applied and must_apply:
        return "Refused: the condition is not true for any input tried so far. Run one that meets it first."
    if not wrong:
        return None
    wrong.sort(key=lambda found: len(differences(found[0], base)))
    shown = [f"{inputs(env, base)} -> {result(out)}, but the rule gives {plain(want)}" for env, out, want in wrong]
    return "\n".join([f"Wrong for {len(wrong)} of {applied} known results that it covers:", *shown[:MAX_SHOWN]])


def contradicted(rule: ParsedRule, program: Program) -> str | None:
    """Two known results that differ, although only the value that should change nothing was different."""
    groups: dict[tuple, tuple[dict, Outcome]] = {}
    base = base_case(program.harness, program.today)
    for env, outcome in program.history:
        full = seen(program.harness, env) | {"today": program.today}
        if outcome.kind not in ("ok", "app_error") or evaluate(rule.when, full) is not True:
            continue
        others = tuple(value for name, value in env.items() if name != rule.inert)
        first_env, first = groups.setdefault(others, (env, outcome))
        if not same_result(first, outcome, rule.target):
            pair = [f"{inputs(e, base)} -> {result(o)}" for e, o in ((first_env, first), (env, outcome))]
            return "\n".join([f"Wrong: {rule.inert} does change the result:", *pair])
    return None


def inputs(env: dict, base: dict) -> str:
    return ", ".join(f"{n} = {plain(v)}" for n, v in differences(env, base).items()) or "the normal case"


def result(outcome: Outcome) -> str:
    if outcome.kind == "timeout":
        return "ran out of time"
    if outcome.kind == "app_error":
        return "an error" if outcome.error == NO_NUMBER else f"error {outcome.error}"
    return ", ".join(f"{name} = {plain(value)}" for name, value in outcome.values.items())

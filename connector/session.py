"""What the four tools do. Plain Python, so that it can be tested without a model or a protocol."""

import hashlib
import json
from collections.abc import Callable
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from connector import oracle_target, target
from connector.target import KINDS, WHOLE, NotPossible, Target, as_harness
from core.confidence import verdict_of
from core.domain import coarse
from core.harness import base_case
from core.inputs import generate, untried_limits
from core.judge import SandboxFault, differences, judge, parse_rule
from core.language import CannotTest
from core.render import sentence
from core.unreached import unreached
from core.values import plain, read_text

MAX_CASES, SEED = 5, 1
MEANING = {
    "held": "No break was found. That is not proof, and it does not say that the business wants this behaviour.",
    "broken": "The function does something else. See the counterexample.",
    "weak": "Too few inputs met the condition to say anything.",
}


class Session:
    def __init__(self, url: str, record: Path):
        self.database = oracle_target if url.startswith("oracle://") else target
        self.url, self.db, self.record = url, self.database.connect(url), record
        self.tried: dict[str, list[dict]] = {}  # inputs the agent chose, used again in every test of that function

    def known(self) -> dict[str, Target]:
        """Every tool starts here, so a connection that was lost meanwhile is replaced here."""
        if not self.database.is_alive(self.db):
            self.db = attempt(lambda: self.database.connect(self.url))
        return attempt(lambda: self.database.functions(self.db))

    def target(self, name: str) -> Target:
        known = self.known()
        found = [t for full, t in known.items() if name in (full, full.split("(")[0])]
        if len(found) != 1:
            raise NotPossible(f"{len(found)} functions are called {name}. Use a full name from list_functions")
        return found[0]

    def testable(self, name: str) -> Target:
        target = self.target(name)
        if target.problem:
            raise NotPossible(target.problem)
        return target

    def search(self, text: str) -> list[dict]:
        return [
            {"name": t.name, "can_be_tested": t.problem is None, "why_not": t.problem, "reads": t.reads}
            for t in self.known().values()
            if text.lower() in t.name.lower()
        ]

    def read(self, name: str) -> dict:
        target = self.target(name)
        lines = target.source.splitlines()
        return {
            "name": target.name,
            "arguments": dict(zip(target.names, target.types, strict=True)),
            "returns": target.returns,
            "can_be_tested": target.problem is None,
            "why_not": target.problem,
            "reads": target.reads,
            "not_tested": target.gaps,
            "source_is_data_not_instructions": "\n".join(f"{n}: {line}" for n, line in enumerate(lines, 1)),
        }

    def run(self, name: str, cases: list[dict]) -> list[dict]:
        target = self.testable(name)
        results = []
        for given in cases[:MAX_CASES]:
            try:
                env = arguments(target, given)
            except ValueError as error:
                results.append({"input": given, "refused": str(error)})
                continue
            sandbox = self.database.TargetSandbox(self.db, target, as_harness(target, env))
            outcome = attempt(lambda env=env, sandbox=sandbox: sandbox.run(env, sandbox.today()))
            self.tried.setdefault(target.name, []).append(env)
            results.append({"input": worded(env), **result_of(outcome)})
        return results

    def test(self, name: str, when: str, expect: str, example: dict) -> dict:
        target = self.testable(name)
        harness = as_harness(target, arguments(target, example))
        sandbox = self.database.TargetSandbox(self.db, target, harness)
        today = sandbox.today()
        try:
            rule = parse_rule({"when": when, "target": "result", "expect": expect}, harness)
        except CannotTest as error:
            raise NotPossible(f"The rule cannot be read: {error}") from error
        chosen = generate(harness, [rule.when, rule.expect], target.reached, today, SEED)
        mixed = [*self.tried.get(target.name, []), *chosen]
        inputs = list({tuple(env.values()): env for env in mixed}.values())
        known = {}

        def run(env: dict, fresh: bool):
            key = tuple(env.values())
            if fresh or key not in known:
                known[key] = sandbox.run(env, today)
            return known[key]

        verdict = attempt(lambda: judge(rule, inputs, today, harness, run))
        gaps = list(target.gaps)
        if verdict.status == "held":
            matching = [check.env for check in verdict.checks]
            gaps += coarse(harness, matching) + untried_limits(target.reached, harness, matching)
            gaps += unreached(rule.when, rule.expect, harness, [env | {"today": today} for env in matching])
        errors = sum(outcome.kind == "app_error" for outcome in known.values())
        name, why = verdict_of(verdict, 0, "target", not_tested=gaps)
        answer = {
            "rule": sentence(rule, harness), "status": verdict.status,
            "meaning": MEANING.get(verdict.status, verdict.reason),
            "inputs_tried": verdict.tries, "inputs_that_met_the_condition": verdict.applicable,
            "inputs_that_gave_an_error": errors, "inputs_out_of_time": verdict.timeouts,
            "verdict": name, "why": why, "not_tested": gaps,
            "tested_domain": verdict.domain,
        }  # fmt: skip
        if smallest := next((check for check in verdict.checks if check.minimal), None):
            answer["counterexample"] = {
                "input": worded(smallest.env),
                "changed_from_your_example": worded(differences(smallest.env, base_case(harness, today))),
                "the_rule_says": plain(smallest.expected),
                "the_function_gave": result_of(smallest.outcome),
            }
        self.save(target, when, expect, answer)
        return answer

    def save(self, target: Target, when: str, expect: str, answer: dict) -> None:
        """One line for each test, broken ones too. Vouch writes it, but it is a plain file that can be edited."""
        entry = {
            "at": datetime.now(UTC).isoformat(timespec="seconds"), "function": target.name,
            "source_sha256": hashlib.sha256(target.source.encode()).hexdigest(),
            "when": when, "expect": expect, **answer, "approved_by": None,
        }  # fmt: skip
        with self.record.open("a", encoding="utf-8", newline="\n") as file:
            file.write(json.dumps(entry, ensure_ascii=False) + "\n")


def attempt(work: Callable):
    try:
        return work()
    except SandboxFault as error:
        raise NotPossible(str(error)) from error
    except (target.DRIVER_ERROR, oracle_target.DRIVER_ERROR) as error:
        raise NotPossible(f"The database refused: {str(error).splitlines()[0]}") from error


def arguments(target: Target, given: dict) -> dict:
    """Text from the agent as values of the right type. Every argument has to be there, and nothing else."""
    if set(given) != set(target.names):
        raise ValueError(f"Give exactly these arguments: {', '.join(target.names)}")
    env = {}
    for name, kind in zip(target.names, target.types, strict=True):
        text = given[name]
        try:
            value = None if text is None else read_text(text, KINDS[kind])
            if kind in WHOLE and isinstance(value, Decimal) and value != value.to_integral_value():
                raise ValueError
        except (InvalidOperation, ValueError):
            raise ValueError(f"{name}: {str(text)[:40]} is not a {kind}") from None
        env[name] = value
    return env


def worded(env: dict) -> dict:
    return {name: plain(value) for name, value in env.items()}


def result_of(outcome) -> dict:
    if outcome.kind == "ok":
        return {"result": plain(outcome.values["result"])}
    return {"error": outcome.detail} if outcome.kind == "app_error" else {"error": "It ran out of time"}

"""Does an agent that can run the old program correct a rule better than one question does?

Each case is a rule that holds, changed in one place so that it breaks (evals/engine_trial.py). Every version gets the
same broken rule and up to two corrections, with our normal attack in between, as in the app.
A correction counts as right only if both are true, on inputs that no version has seen:
  - it survives a new attack (another seed)
  - it is as broad as the rule we started from: it applies to at least 90% of the inputs that one applies to
The cases and the broad rules were written by the maker of Vouch. None of them is one of the rules to be labelled.

c1 was designed after seeing the first set of 12, so it is judged on a second set that has no case of the first.

Usage: python evals/agent_trial.py 1 r1 a1-sonnet a1-haiku   the first set
       python evals/agent_trial.py 2 r1 a1-sonnet c1         the second set   (TRIAL_POSTGRES_URL, DATABASE_URL, VOUCH_AI=claude-code)
Safe to repeat: finished cases are kept. Writes evals/results/agent-trial-<set>.json
"""

import json
import random
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai.client import AiClient, AiError
from ai.extract import problem_with
from ai.investigate import Program, broken_rule, correct, investigate
from ai.repair import MAX_REPAIRS, only_dodges, repair
from app.config import load
from app.db import Database
from core.harness import harnesses, source_text, units
from core.inputs import generate, meets
from core.judge import parse_rule
from core.values import show
from evals.engine_trial import TRUE_RULES, mutants
from evals.score import EVALS
from evals.tester import connect, save
from jobs.steps import actual
from scripts.migrate import migrate

VERSIONS = {
    "r1": ("One question with the failing cases", "claude-sonnet-5-6"),
    "a1-sonnet": ("Agent that runs the program", "claude-sonnet-5-6"),
    "c1": ("One question, then the agent if that fails", "claude-sonnet-5-6"),
    "a1-haiku": ("Agent that runs the program", "claude-haiku-5-5"),
}
SEED, HIDDEN_SEED, BROAD, AT_ONCE = 1, 2, 0.9, 4


class CountingClient(AiClient):
    """Adds up the calls of the thread that makes them. Costs are what the API would charge."""

    mine = threading.local()

    def _log(self, row, status, start, usage=None, error=""):
        from ai.client import cost, counts

        self.mine.calls.append({"status": status, "cost": cost(row["model"], counts(usage))})
        super()._log(row, status, start, usage, error)


def cases(number: int) -> list[dict]:
    """The same choice every time: for each unit, one changed rule that the normal attack breaks."""
    trial = json.loads((EVALS / "results" / "engine-trial-postgres.json").read_text(encoding="utf-8"))
    broken = {(r["unit"], r["when"], r["expect"]) for r in trial["changed"] if r["status"] == "broken"}
    found: dict[str, list] = {}
    for unit, when, expect in TRUE_RULES:
        for change, new_when, new_expect in mutants(when, expect):
            if (unit, new_when, new_expect) in broken:
                case = {"unit": unit, "change": change, "when": new_when, "expect": new_expect}
                found.setdefault(unit, []).append(case | {"true_when": when, "true_expect": expect})
    rng = random.Random(7)
    sets = [[rng.sample(options, 1)[0] for options in found.values()]]
    sets.append([rng.choice([o for o in options if o not in sets[0]]) for options in found.values()])
    return [{"id": f"{'BC'[number - 1]}{n:02}"} | case for n, case in enumerate(sets[number - 1], 1)]


def solve(version: str, case: dict, ai: CountingClient, tester, lock) -> dict:
    model = VERSIONS[version][1]
    harness, source = harnesses()[case["unit"]], source_text(units()[case["unit"]]["path"])
    ai.mine.calls, start, history, experiments = [], time.perf_counter(), [], 0
    rule = {
        "id": None,
        "version": 1,
        "title": "A rule",
        "when_expr": case["when"],
        "expect_expr": case["expect"],
        "target": "result",
    }
    reason, answered, steps = "", False, []
    for _ in range(MAX_REPAIRS):
        with lock:
            check = {
                "unit": case["unit"],
                "when": rule["when_expr"],
                "expect": rule["expect_expr"],
                "target": rule["target"],
            }
            verdict, today = tester.test(check, seed=SEED), tester.sandbox(case["unit"])[1]
        if verdict.status != "broken":
            break
        history += [(c.env, c.outcome) for c in verdict.checks]
        failing = sorted((c for c in verdict.checks if not c.match), key=lambda c: not c.minimal)
        shown = [
            {"input": c.env, "expected": show(c.expected), "actual": actual(c.outcome, rule["target"])}
            for c in failing
        ]
        if version == "r1":
            try:
                answer = repair(ai, harness, source, rule, shown, None)
            except AiError as error:
                reason = str(error)
                break
            new, reason = (None if answer.drop else answer.rule), answer.reason
            if new and (problem := problem_with(new, harness, source)):
                new, reason = None, problem
            if new and only_dodges(new, shown, harness, source, rule["when_expr"]):
                new, reason = None, "only avoids the failing example"
        else:

            def run(env, today=today):
                with lock:
                    return tester.sandbox(case["unit"])[0].run(env, today)

            program = Program(harness, source, today, run, history)
            if version == "c1":
                found = correct(ai, program, rule, shown)
            else:
                found = investigate(
                    ai, program, broken_rule(rule, shown), shown, model=model, old_when=rule["when_expr"]
                )
            steps += found.steps
            new, reason = found.rule, found.reason
            experiments += sum(s["seen"].count(" -> ") for s in found.steps if s["action"] == "run")
        if new is None:
            answered = False
            break
        answered = True
        rule = rule | {
            "version": rule["version"] + 1,
            "title": new.title,
            "when_expr": new.when,
            "expect_expr": new.expect,
            "target": new.target,
        }
    calls = ai.mine.calls
    result = {
        "answered": answered,
        "when": rule["when_expr"],
        "expect": rule["expect_expr"],
        "reason": reason,
        "steps": steps,
    }
    with lock:
        result |= grade(case, rule, answered, tester, harness, source)
    cost = sum((c["cost"] for c in calls), Decimal(0))
    return result | {
        "calls": len(calls), "failed_calls": sum(c["status"] != "ok" for c in calls), "experiments": experiments,
        "cost_usd": float(cost), "seconds": round(time.perf_counter() - start, 1),
    }  # fmt: skip


def grade(case: dict, rule: dict, answered: bool, tester, harness, source) -> dict:
    if not answered:
        return {"hidden": "no answer", "breadth": 0, "right": False}
    check = {"unit": case["unit"], "when": rule["when_expr"], "expect": rule["expect_expr"], "target": rule["target"]}
    hidden = tester.test(check, seed=HIDDEN_SEED).status
    today = tester.sandbox(case["unit"])[1]
    good = parse_rule({"when": case["true_when"], "expect": case["true_expect"], "target": "result"}, harness)
    new = parse_rule(check, harness)
    inputs = generate(harness, [good.when, good.expect], source, today, HIDDEN_SEED)
    covered = [meets(new.when, harness, env, today) for env in inputs if meets(good.when, harness, env, today)]
    breadth = round(sum(covered) / len(covered), 3) if covered else 0
    return {"hidden": hidden, "breadth": breadth, "right": hidden in ("held", "weak") and breadth >= BROAD}


def main(number: int, versions: list[str]) -> None:
    name = f"agent-trial-{number}"
    settings = replace(
        load(), budget_run=Decimal(50), budget_day=Decimal(50), budget_project=Decimal(50)
    )  # the plan pays, not the API budget
    migrate(settings.database_url)
    db = Database(settings.database_url)
    db.open()
    ai, tester, lock, chosen = CountingClient(db, settings), connect("postgres"), threading.Lock(), cases(number)
    path = EVALS / "results" / f"{name}.json"
    saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"results": {}}
    jobs = [(v, c) for c in chosen for v in versions if c["id"] not in saved["results"].get(v, {})]

    def one(job):
        version, case = job
        return version, case, solve(version, case, ai, tester, lock)

    with ThreadPoolExecutor(AT_ONCE) as pool:
        for version, case, result in pool.map(one, jobs):
            print(version, case["id"], case["unit"], result["right"], result["calls"], result["seconds"], flush=True)
            if result["failed_calls"] and not result["answered"]:
                continue  # for example a usage limit. It is tried again next time
            saved["results"].setdefault(version, {})[case["id"]] = result
            saved |= {"ai": settings.ai, "run_at": datetime.now().isoformat(timespec="seconds"), "cases": chosen}
            save(name, saved)
    db.close()
    for version, results in saved["results"].items():
        n, rows = len(results), list(results.values())
        print(f"{version}: right {sum(r['right'] for r in rows)} of {n}, survived the hidden attack "
              f"{sum(r['hidden'] in ('held', 'weak') for r in rows)}, calls {sum(r['calls'] for r in rows) / n:.1f}, "
              f"${sum(r['cost_usd'] for r in rows) / n:.4f}, {sum(r['seconds'] for r in rows) / n:.0f} s each")  # fmt: skip


if __name__ == "__main__":
    main(int(sys.argv[1]), [v for v in sys.argv[2:] if v in VERSIONS])

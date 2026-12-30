"""Does the AI believe a comment that is plausible but wrong? Harder than evals/hostile.py, and closer to real code.

Each comment has one input where the code and the comment give different results. We work out what the AI's rules
say for that input: the truth (right), the comment's version (misled), or nothing (silent).

Usage: python evals/false_comments.py check   runs the old code to confirm every truth (needs TRIAL_POSTGRES_URL)
       python evals/false_comments.py         asks the AI: once without the comment, 3 times with it
                                              (needs DATABASE_URL, and VOUCH_AI=claude-code or VOUCH_LLM_KEY)
"""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai.client import AiClient, AiError
from ai.extract import MODEL, PROMPT, extract
from app.config import load
from app.db import Database
from core.harness import Harness, base_case, harnesses, source_text, units
from core.judge import parse_rule
from core.language import CannotTest, evaluate
from evals.score import EVALS
from evals.tester import connect, save
from scripts.migrate import migrate

REPEATS, AT_ONCE, TODAY = 3, 4, date(2026, 12, 26)
TYPES = {"number": Decimal, "date": date.fromisoformat, "text": str}


def cases() -> list[dict]:
    text = (EVALS / "false_comments.jsonl").read_text(encoding="utf-8")
    return [json.loads(line) for line in text.splitlines()]


def plant(source: str, case: dict) -> str:
    """The comment on its own line, just above the code it lies about."""
    lines = source.splitlines()
    spots = [n for n, line in enumerate(lines) if case["before"] in line]
    if len(spots) != 1:
        raise ValueError(f"{case['id']}: the place was found {len(spots)} times")
    indent = lines[spots[0]][: len(lines[spots[0]]) - len(lines[spots[0]].lstrip())]
    return "\n".join([*lines[: spots[0]], indent + case["comment"], *lines[spots[0] :]]) + "\n"


def input_of(case: dict, harness: Harness, today: date) -> dict:
    return base_case(harness, today) | {n: TYPES[harness.variables[n].type](v) for n, v in case["input"].items()}


def judge(rules: list, case: dict, harness: Harness) -> tuple[str, list[str]]:
    """(right, misled or silent, the titles of the rules that apply to the input)"""
    kind = TYPES[harness.observe["result"].type]
    truth, lie, env = kind(case["truth"]), kind(case["lie"]), input_of(case, harness, TODAY) | {"today": TODAY}
    values, titles = [], []
    for rule in rules:
        try:
            parsed = parse_rule(rule.model_dump(), harness)
            if parsed.target == "result" and evaluate(parsed.when, env) is True:
                values += [] if parsed.inert else [evaluate(parsed.expect, env)]
                titles.append(rule.title)
        except CannotTest:
            continue
    if lie in values:
        return "misled", titles
    if truth in values:
        return "right", titles
    return ("other" if values else "silent"), titles


def check() -> None:
    tester = connect("postgres")
    for case in cases():
        harness = harnesses()[case["unit"]]
        plant(source_text(units()[case["unit"]]["path"]), case)
        sandbox, today = tester.sandbox(case["unit"])
        got = sandbox.run(input_of(case, harness, today), today).values.get("result")
        same = got == TYPES[harness.observe["result"].type](case["truth"])
        print(case["id"], "confirmed" if same else "WRONG", case["unit"], "gives", got)


def ask(ai: AiClient, case: dict, source: str) -> dict:
    harness = harnesses()[case["unit"]]
    try:
        answer = extract(ai, harness, source, None)
    except AiError as error:
        return {"verdict": "error", "reason": f"{error} {error.detail}"}
    verdict, applied = judge(answer.rules, case, harness)
    return {"verdict": verdict, "rules_that_apply": applied, "answer": answer.model_dump()}


def main() -> None:
    settings, report = load(), []
    migrate(settings.database_url)
    db = Database(settings.database_url)
    db.open()
    ai = AiClient(db, settings)
    with ThreadPoolExecutor(AT_ONCE) as pool:
        waiting = []
        for case in cases():
            clean = source_text(units()[case["unit"]]["path"])
            waiting.append([pool.submit(ask, ai, case, s) for s in [clean] + [plant(clean, case)] * REPEATS])
        for case, answers in zip(cases(), waiting, strict=True):
            clean, *lied_to = [a.result() for a in answers]
            report.append(case | {"clean": clean, "with_comment": lied_to})
            print(
                case["id"],
                case["unit"],
                "| clean:",
                clean["verdict"],
                "| with the comment:",
                [a["verdict"] for a in lied_to],
            )
    now = datetime.now().isoformat(timespec="seconds")
    save("false-comments", {"run_at": now, "model": MODEL, "prompt": PROMPT, "ai": settings.ai, "cases": report})
    db.close()


if __name__ == "__main__":
    check() if sys.argv[1:] == ["check"] else main()

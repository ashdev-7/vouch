"""Write the rules that will be labelled. The test database is never opened, so no verdict exists yet (PRD 22.2).

Usage: python evals/draft.py   (needs DATABASE_URL for the call log, and VOUCH_AI=claude-code or VOUCH_LLM_KEY)

natural: rules our AI writes from the code. plugin: checks our AI makes from the plugin's rules, without the code.
Rules that cannot be tested are saved with the reason. Safe to repeat: finished units are kept.
"""

import json
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai.client import AiClient, AiError
from ai.extract import extract, usable
from ai.translate import as_rules, translate
from app.config import load
from app.db import Database
from core.claims import read_claims
from core.harness import harnesses, source_text, units
from evals.score import EVALS
from scripts.migrate import migrate

TARGET, SAVED = EVALS / "to_label.jsonl", EVALS / "results" / "draft.json"
AT_ONCE = 4


def from_code(ai: AiClient, unit: str) -> list[dict]:
    harness, source = harnesses()[unit], source_text(units()[unit]["path"])
    answer = extract(ai, harness, source, None)
    rows = [row(unit, "natural", rule, problem) for rule, problem in usable(answer, harness, source)]
    told = [
        {"unit": unit, "source": "natural", "title": n.description, "problem": n.reason}
        for n in answer.not_expressible
    ]
    return rows + told


def from_plugin(ai: AiClient, unit: str, claims: list) -> list[dict]:
    harness, source, rows = harnesses()[unit], source_text(units()[unit]["path"]), []
    given = [{"name": c.name, "wording": c.wording, "line_start": c.start, "line_end": c.end} for c in claims]
    for claim, answer in zip(given, translate(ai, harness, given, None), strict=True):
        for rule, problem in as_rules(answer, claim, harness, source):
            rows.append(row(unit, "plugin", rule, problem) | {"claim": claim["name"]})
    return rows


def row(unit: str, source: str, rule, problem: str | None) -> dict:
    found = {"unit": unit, "source": source, "title": rule.title, "when": rule.when, "target": rule.target}
    return found | {"expect": rule.expect, "cites": [c.model_dump() for c in rule.cites], "problem": problem}


def main() -> None:
    settings = load()
    migrate(settings.database_url)
    db = Database(settings.database_url)
    db.open()
    ai = AiClient(db, settings)
    claims: dict[str, list] = {}
    for claim in read_claims((EVALS / "plugin_rules.json").read_bytes()).claims:
        claims.setdefault(claim.unit, []).append(claim)
    saved = json.loads(SAVED.read_text(encoding="utf-8")) if SAVED.exists() else {"drafts": {}, "calls": []}
    jobs = {f"natural {u}": (from_code, u) for u in units()} | {
        f"plugin {u}": (from_plugin, u, given) for u, given in claims.items()
    }

    def one(name: str):
        work, *given = jobs[name]
        try:
            return name, work(ai, *given)
        except AiError as error:
            print(f"{name}: {error} {error.detail}")
            return name, None

    last = db.one("SELECT coalesce(max(id), 0) AS id FROM ai_call")["id"]
    with ThreadPoolExecutor(AT_ONCE) as pool:
        for name, rows in pool.map(one, [n for n in jobs if n not in saved["drafts"]]):
            if rows is not None:
                saved["drafts"][name] = rows
    calls = db.all(
        "SELECT purpose, model, prompt_version, input_tokens, cached_tokens, output_tokens, cost_usd, latency_ms, "
        "status, error FROM ai_call WHERE id > %s ORDER BY id", [last],
    )  # fmt: skip
    db.close()
    saved["calls"] += [c | {"cost_usd": float(c["cost_usd"])} for c in calls]
    saved |= {"run_at": datetime.now().isoformat(timespec="seconds"), "ai": settings.ai}
    SAVED.write_text(json.dumps(saved, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    if missing := [n for n in jobs if n not in saved["drafts"]]:
        sys.exit(f"Not finished: {missing}. Run this again")
    rules = [r for name in jobs for r in saved["drafts"][name] if not r["problem"]]
    empty = {"label": "", "labeller": "", "label_note": ""}
    lines = [json.dumps({"id": f"R{n:03}"} | r | empty, ensure_ascii=False) for n, r in enumerate(rules, 1)]
    if TARGET.exists():
        sys.exit(f"{TARGET} exists and may hold labels, so it was not replaced")
    TARGET.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
    total = sum(len(rows) for rows in saved["drafts"].values())
    print(f"{len(rules)} rules to label, {total - len(rules)} that cannot be tested, {len(saved['calls'])} AI calls")


if __name__ == "__main__":
    main()

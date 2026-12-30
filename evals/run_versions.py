"""Score the versions of PRD 22.3 on evals/rules.jsonl and write evals/REPORT.md.

Usage: python evals/run_versions.py v1 v2 --db oracle     no AI key needed
       python evals/run_versions.py v0                    needs VOUCH_LLM_KEY and DATABASE_URL
       python evals/run_versions.py b0 --file <verdicts>  reads the verdicts that plain Claude Code wrote
       python evals/run_versions.py                       only writes the report again
"""

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.harness import harnesses
from evals.score import EVALS, read_rules, score, table
from evals.tester import connect, save

VERSIONS = {
    "b0": "Plain Claude Code",
    "v0": "AI reads the code",
    "v1": "Listed values and random mixes",
    "v2": "Boundaries, code constants, shrinking",
}


def file_name(version: str, database: str) -> str:
    """Oracle gets its own file, so that neither database overwrites the scores of the other."""
    return f"version-{version}-oracle" if database == "oracle" else f"version-{version}"


def run_attack(rules: list[dict], tester, targeted: bool) -> dict[str, dict]:
    results = {}
    for rule in rules:
        start = time.perf_counter()
        if (why := tester.preflight(harnesses()[rule["unit"]])) and why.startswith("skipped"):
            results[rule["id"]] = {"status": "cannot_test", "reason": why, "seconds": 0}
            continue
        report = tester.report({k: rule[k] for k in ("unit", "when", "target", "expect")}, targeted)
        results[rule["id"]] = report | {"seconds": round(time.perf_counter() - start, 3)}
    return results


def run_reading(rules: list[dict]) -> dict[str, dict]:
    from ai.client import AiClient, AiError
    from ai.judge_baseline import judge
    from app.config import load
    from app.db import Database
    from core.harness import source_text, units

    settings = load()
    db, results = Database(settings.database_url), {}
    db.open()
    ai = AiClient(db, settings)
    for rule in rules:
        unit, start = rule["unit"], time.perf_counter()
        last = db.one("SELECT coalesce(max(id), 0) AS id FROM ai_call")["id"]
        try:
            answer = judge(ai, harnesses()[unit], source_text(units()[unit]["path"]), rule)
            result = {"status": "held" if answer.verdict == "true" else "broken", "reason": answer.reason}
        except AiError as error:
            result = {"status": "cannot_test", "reason": str(error)}
        cost = db.one("SELECT coalesce(sum(cost_usd), 0) AS n FROM ai_call WHERE id > %s", [last])["n"]
        results[rule["id"]] = result | {"cost_usd": float(cost), "seconds": round(time.perf_counter() - start, 3)}
    db.close()
    return results


def read_verdicts(path: Path) -> dict[str, dict]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    status = {"true": "held", "false": "broken", True: "held", False: "broken"}
    return {row["id"]: {"status": status[row["verdict"]], "reason": row.get("reason", "")} for row in rows}


def write_report(rules: list[dict]) -> None:
    saved = {}
    for database, ending in (("postgres", ""), ("oracle", " on Oracle")):
        for name in VERSIONS:
            path = EVALS / "results" / f"{file_name(name, database)}.json"
            if path.exists():
                data = json.loads(path.read_text(encoding="utf-8"))
                saved[name.upper() + ending] = data | {"means": VERSIONS[name]}
    parts = ["# Eval report", "", "Written by `evals/run_versions.py` from the files in `evals/results/`.", ""]
    who = ", ".join(sorted({rule["labeller"] for rule in rules}))
    parts += [f"**Labels by:** {who}. At least one label looks wrong: see `evals/FAILURES.md`.", ""]
    parts += [f"- **{n}** {d['means']}: {d['database']}, {d['run_at'][:10]}" for n, d in saved.items()]
    for source in ("natural", "plugin", "seeded"):
        chosen = [r for r in rules if r["source"] == source]
        if chosen and saved:
            parts += ["", f"## {source.capitalize()} rules: {len(chosen)}", ""]
            parts.append(table({n: score(chosen, d["results"]) for n, d in saved.items()}))
    parts += ["", "Every miss and false alarm is explained in `evals/FAILURES.md`.", ""]
    (EVALS / "REPORT.md").write_text("\n".join(parts), encoding="utf-8", newline="\n")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("versions", nargs="*", choices=[*VERSIONS, []])
    parser.add_argument("--db", default="oracle", choices=["oracle", "postgres"])
    parser.add_argument("--file", type=Path)
    args = parser.parse_args()
    rules = read_rules()
    if not rules:
        sys.exit("evals/rules.jsonl does not exist yet. See evals/LABELLING.md")
    tester = connect(args.db) if {"v1", "v2"} & set(args.versions) else None
    for name in args.versions:
        if name == "b0":
            results, where = read_verdicts(args.file), "Claude Code"
        elif name == "v0":
            results, where = run_reading(rules), "no database"
        else:
            tester.cache.clear()  # so that each version pays for its own database runs
            results, where = run_attack(rules, tester, targeted=name == "v2"), args.db
        now = datetime.now().isoformat(timespec="seconds")
        save(file_name(name, where), {"version": name, "database": where, "run_at": now, "results": results})
        print(name, json.dumps(score(rules, results), indent=1))
    write_report(rules)


if __name__ == "__main__":
    main()

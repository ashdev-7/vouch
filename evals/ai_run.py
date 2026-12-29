"""How many rules of a real run were wrong? Tests every rule the AI wrote again, without AI.

Usage: python evals/ai_run.py postgres [a run saved by scripts/record_run.py]

Without a saved run it takes the rules from its own result file, so anybody can repeat it.
"""

import gzip
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.sources import ROOT
from evals.tester import connect, save

NAME = "ai-run-1"
RESULT = ROOT / "evals" / "results" / f"{NAME}.json"


def from_saved_run(path: Path) -> dict:
    """The rules as the AI first wrote them. Its later corrections have a parent, so they are left out."""
    data = json.loads(gzip.decompress(path.read_bytes()))
    run, first = data["run"], [rule for rule in data["rules"] if rule["parent_id"] is None]
    times = [datetime.fromisoformat(run[key]) for key in ("created_at", "finished_at")]
    names = {"unit": "unit", "title": "title", "when": "when_expr", "target": "target", "expect": "expect_expr"}
    return {
        "run": run["id"],
        "functions": len(data["units"]),
        "ai_calls": len(data["calls"]),
        "ai_cost_usd": round(sum(float(call["cost_usd"]) for call in data["calls"]), 2),
        "minutes": round((times[1] - times[0]).total_seconds() / 60),
        "statements": len(first),
        "rules": [{k: rule[v] for k, v in names.items()} for rule in first if rule["status"] != "cannot_test"],
    }


def main() -> None:
    source = from_saved_run(Path(sys.argv[2])) if len(sys.argv) > 2 else json.loads(RESULT.read_text(encoding="utf-8"))
    tester = connect(sys.argv[1])
    keys = ("unit", "title", "when", "target", "expect")
    rules = [tester.report({key: rule[key] for key in keys}) for rule in source.pop("rules")]
    counts = Counter(rule["verdict"] for rule in rules)
    source.pop("made", None)  # the new result gets its own
    save(NAME, source | {"tested_again_on": sys.argv[1], "verdicts": counts, "rules": rules})
    print(f"{source['statements']} statements, {len(rules)} rules that can be tested: {dict(counts)}")


if __name__ == "__main__":
    main()

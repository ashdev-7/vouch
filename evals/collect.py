"""Collect rules to label. The output has no verdicts, so that the labeller cannot see them (PRD 22.2).

Usage: python evals/collect.py natural <run id>   rules the AI really wrote, from the app's database
       python evals/collect.py seeded <count>     changed versions of rules already labelled "true"
Both add to evals/to_label.jsonl. Label there, then move the lines to evals/rules.jsonl.
"""

import json
import os
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.db import Database
from evals.engine_trial import mutants
from evals.score import EVALS, read_rules

TARGET = EVALS / "to_label.jsonl"


def natural(run_id: str) -> list[dict]:
    """First versions only. A corrected rule was written after seeing a failing case."""
    db = Database(os.environ["DATABASE_URL"])
    db.open()
    rows = db.all(
        "SELECT u.name AS unit, r.when_expr, r.target, r.expect_expr, r.cites FROM rule r "
        "JOIN code_unit u ON u.id = r.unit_id WHERE r.run_id = %s AND r.origin = 'ai' "
        "AND r.sentence NOT LIKE 'This rule cannot be tested%%' ORDER BY u.id, r.created_at, r.id",
        [run_id],
    )
    db.close()
    return [
        {"unit": r["unit"], "when": r["when_expr"], "target": r["target"], "expect": r["expect_expr"],
         "source": "natural", "cites": r["cites"]}
        for r in rows
    ]  # fmt: skip


def seeded(count: int) -> list[dict]:
    """A fixed random choice, spread over the units."""
    found = []
    for rule in read_rules():
        if rule["label"] == "true" and rule["source"] == "natural":
            for change, when, expect in mutants(rule["when"], rule["expect"]):
                found.append(
                    {k: rule[k] for k in ("unit", "target", "cites")}
                    | {"when": when, "expect": expect, "source": "seeded", "from": rule["id"], "change": change}
                )
    random.Random(1).shuffle(found)
    by_unit: dict[str, int] = {}
    for rule in found:
        rule["turn"] = by_unit[rule["unit"]] = by_unit.get(rule["unit"], 0) + 1
    found.sort(key=lambda rule: rule.pop("turn"))
    return found[:count]


def main() -> None:
    kind, value = sys.argv[1:3]
    rows = natural(value) if kind == "natural" else seeded(int(value))
    first = len(read_rules()) + (len(TARGET.read_text(encoding="utf-8").splitlines()) if TARGET.exists() else 0) + 1
    with TARGET.open("a", encoding="utf-8", newline="\n") as file:
        for number, row in enumerate(rows, first):
            empty = {"label": "", "labeller": "", "label_note": ""}
            file.write(json.dumps({"id": f"R{number:03}"} | row | empty, ensure_ascii=False) + "\n")
    print(f"{len(rows)} rules added to {TARGET}")


if __name__ == "__main__":
    main()

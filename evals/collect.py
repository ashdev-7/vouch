"""Add changed versions of rules already labelled "true". They need a label too, and have no verdict (PRD 22.2).

Usage: python evals/collect.py <count>
Adds to evals/to_label.jsonl. Label there, then move the lines to evals/rules.jsonl. evals/draft.py comes first.
"""

import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals.engine_trial import mutants
from evals.score import EVALS, read_rules

TARGET = EVALS / "to_label.jsonl"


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
    rows = seeded(int(sys.argv[1]))
    first = len(read_rules()) + (len(TARGET.read_text(encoding="utf-8").splitlines()) if TARGET.exists() else 0) + 1
    with TARGET.open("a", encoding="utf-8", newline="\n") as file:
        for number, row in enumerate(rows, first):
            empty = {"label": "", "labeller": "", "label_note": ""}
            file.write(json.dumps({"id": f"R{number:03}"} | row | empty, ensure_ascii=False) + "\n")
    print(f"{len(rows)} rules added to {TARGET}")


if __name__ == "__main__":
    main()

"""Build evals/study.json for the timed study (PRD 23), from two lists of 10 labelled rules.

Usage: python evals/make_study.py R001,R002,... R011,R012,... <participants>
Prints one private link per participant. Set A and B must have the same number of false rules.
"""

import json
import secrets
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.harness import harnesses
from core.values import show
from evals.score import EVALS, read_rules
from evals.tester import connect


def item(rule: dict, tester) -> dict:
    """What a participant may see. The label is left out on purpose."""
    harness = harnesses()[rule["unit"]]
    report = tester.report({k: rule[k] for k in ("unit", "when", "target", "expect")})
    if report["status"] not in ("held", "weak", "broken"):
        raise ValueError(f"{rule['id']} cannot be used, because it is {report['status']}")
    target = harness.observe[rule["target"]].label
    shown = {k: report[k] for k in ("unit", "sentence", "status", "tries", "applicable", "not_tested")}
    shown |= {"cites": rule["cites"], "target": target, "case": None}
    if report["status"] == "broken":
        actual = report["actual"] if isinstance(report["actual"], str) else show(report["actual"])
        changed = [f"{harness.variables[n].label} is {show(v)}" for n, v in report["changed"].items()]
        shown["case"] = {"changed": changed, "expected": show(report["expected"]), "actual": actual}
    return shown


def plans(first: list[str], second: list[str], people: int) -> list[list]:
    """Four orders: which method comes first, and which set it is used on."""
    orders = [
        [(first, "reading"), (second, "vouch")],
        [(first, "vouch"), (second, "reading")],
        [(second, "reading"), (first, "vouch")],
        [(second, "vouch"), (first, "reading")],
    ]
    return [[[ref, arm] for refs, arm in orders[n % 4] for ref in refs] for n in range(people)]


def main() -> None:
    first, second = (text.split(",") for text in sys.argv[1:3])
    rules = {rule["id"]: rule for rule in read_rules()}
    wrong = [sum(rules[i]["label"] != "true" for i in refs) for refs in (first, second)]
    if wrong[0] != wrong[1] or len(first) != len(second) or set(first) & set(second):
        sys.exit(f"The sets must be separate, equally long and have equally many false rules, not {wrong}")
    tester = connect("oracle")
    items = {ref: item(rules[ref], tester) for ref in first + second}
    codes = {f"p-{secrets.token_hex(5)}": plan for plan in plans(first, second, int(sys.argv[3]))}
    text = json.dumps({"items": items, "codes": codes}, indent=1, ensure_ascii=False)
    (EVALS / "study.json").write_text(text + "\n", encoding="utf-8", newline="\n")
    print(*[f"/study/{code}" for code in codes], sep="\n")


if __name__ == "__main__":
    main()

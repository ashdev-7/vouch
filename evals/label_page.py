"""Choose the rules to label and make a page to label them on. No verdict exists at this point (PRD 22.2).

Usage: python evals/label_page.py                  writes .cache/adempiere/label.html, to open in a browser
       python evals/label_page.py --save <file> --labeller <who>   checks the saved labels, adds them to evals/rules.jsonl

The page shows only rules without a label, and source code of ADempiere, so it stays in .cache/ and is never committed.
"""

import argparse
import html
import json
import random
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.harness import Harness, harnesses, source_text, units
from core.judge import parse_rule
from core.render import sentence
from core.sources import CACHE
from evals.score import EVALS, LABELS

DRAFTS, CHOSEN, PAGE = EVALS / "to_label.jsonl", EVALS / "chosen.jsonl", CACHE / "label.html"
RULES = EVALS / "rules.jsonl"
TEMPLATE = Path(__file__).parent / "label_page.html"
NATURAL = 31  # with one check for each of the plugin's 19 rules this makes 50. The first 40 came with 21


def lines(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def choose(rules: list[dict]) -> list[dict]:
    """A fixed random choice: one check for each plugin rule, and our own rules spread over the units."""
    rng, groups = random.Random(1), {}
    for rule in rules:
        groups.setdefault((rule["source"], rule["unit"], rule.get("claim")), []).append(rule)
    for group in groups.values():
        rng.shuffle(group)
    plugin = [group[0] for key, group in groups.items() if key[0] == "plugin"]
    own = [group for key, group in groups.items() if key[0] == "natural"]
    longest = max(map(len, own))
    natural = [group[turn] for turn in range(longest) for group in own if turn < len(group)][:NATURAL]
    return sorted(plugin + natural, key=lambda rule: (rule["unit"], rule["id"]))


def listing(unit: str, cites: list[dict]) -> str:
    cited = {n for cite in cites for n in range(cite["start"], cite["end"] + 1)}
    rows = []
    for number, line in enumerate(source_text(units()[unit]["path"]).splitlines(), 1):
        mark = ' class="cited"' if number in cited else ""
        rows.append(f"<span{mark}>{number:4} {html.escape(line)}\n</span>")
    return "".join(rows)


def setup(harness: Harness) -> str:
    """What the names mean. It does not say what our tests change, or the labels would repeat our blind spots."""
    rows = []
    for name, variable in harness.variables.items():
        column = f", the column {variable.set.split('@')[0]}" if variable.set else ""
        rows.append(f"{name}: {variable.label}{column}")
    return html.escape("\n".join(rows))


def card(rule: dict) -> dict:
    harness = harnesses()[rule["unit"]]
    called = [n for n in units()[rule["unit"]].get("needs", [])]
    return {
        "id": rule["id"], "unit": rule["unit"], "about": harness.description,
        "sentence": sentence(parse_rule(rule, harness), harness),
        "check": f"when {rule['when']}\n{rule['target']} = {rule['expect']}",
        "code": listing(rule["unit"], rule["cites"]), "setup": setup(harness),
        "scope": [limit.about for limit in harness.not_tested if limit.effect == "scope"],
        "called": [{"name": name, "code": listing(name, [])} for name in called],
    }  # fmt: skip


def unlabelled() -> list[dict]:
    done = {rule["id"] for rule in lines(RULES)} if RULES.exists() else set()
    return [rule for rule in lines(CHOSEN) if rule["id"] not in done]


def save(file: Path, labeller: str) -> None:
    answers, rules = json.loads(file.read_text(encoding="utf-8")), unlabelled()
    for rule in rules:
        answer = answers.get(rule["id"], {})
        if answer.get("label") not in LABELS:
            sys.exit(f"{rule['id']} has no label yet")
        rule |= {"label": answer["label"], "label_note": answer.get("note", ""), "labeller": labeller}
    with RULES.open("a", encoding="utf-8", newline="\n") as target:  # labels that exist are never replaced
        target.writelines(json.dumps(rule, ensure_ascii=False) + "\n" for rule in rules)
    print(f"{len(rules)} labels saved. Commit them before any version is scored")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--save", type=Path)
    parser.add_argument("--labeller", help="who decided the labels, for example: developer, or AI assistant")
    args = parser.parse_args()
    if args.save and not args.labeller:
        parser.error("--save needs --labeller. The report says who decided the labels")
    if args.save:
        return save(args.save, args.labeller)
    if not CHOSEN.exists():
        text = "\n".join(json.dumps(rule, ensure_ascii=False) for rule in choose(lines(DRAFTS)))
        CHOSEN.write_text(text + "\n", encoding="utf-8", newline="\n")
    cards = [card(rule) for rule in unlabelled()]
    data = json.dumps(cards, ensure_ascii=False).replace("</", "<\\/")
    PAGE.write_text(TEMPLATE.read_text(encoding="utf-8").replace("/*CARDS*/[]", data), encoding="utf-8")
    print(f"{len(cards)} rules on {PAGE}")
    return None


if __name__ == "__main__":
    main()

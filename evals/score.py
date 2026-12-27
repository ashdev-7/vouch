"""Scores for the main dataset (PRD 22.4). Pure functions, so CI can check saved results without an AI key."""

import json
from statistics import median

from core.confidence import SUPPORTED
from core.sources import ROOT

EVALS = ROOT / "evals"
LABELS = {"true", "false", "incomplete"}


def read_rules() -> list[dict]:
    path = EVALS / "rules.jsonl"
    if not path.exists():
        return []
    rules = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    for rule in rules:
        if rule["label"] not in LABELS or rule["source"] not in ("natural", "plugin", "seeded"):
            raise ValueError(f"{rule['id']}: label or source is not valid")
    if len({r["id"] for r in rules}) != len(rules):
        raise ValueError("two rules have the same id")
    return rules


def score(rules: list[dict], results: dict[str, dict]) -> dict:
    """results: rule id -> {status, tries, cost_usd, seconds}. Every rule needs a result."""
    if missing := [r["id"] for r in rules if r["id"] not in results]:
        raise ValueError(f"no result for {missing}")
    wrong = [r["id"] for r in rules if r["label"] != "true"]
    right = [r["id"] for r in rules if r["label"] == "true"]
    status = {name: result["status"] for name, result in results.items()}
    missed = [i for i in wrong if status[i] != "broken"]
    raised = [i for i in status if status[i] == "broken" and i in {*wrong, *right}]
    tries = [results[i]["tries"] for i in wrong if status[i] == "broken" and results[i].get("tries")]
    return {
        "rules": len(rules),
        "false_rules": len(wrong),
        "true_rules": len(right),
        "caught": sum(status[i] == "broken" for i in wrong),
        "false_alarms": sum(status[i] == "broken" for i in right),
        "called_wrong": len(raised),
        "supported_but_wrong_ids": [i for i in wrong if results[i].get("verdict") == SUPPORTED],
        "missed_but_warned_ids": [i for i in missed if results[i].get("not_tested")],
        "cannot_test": sum(status[r["id"]] == "cannot_test" for r in rules),
        "weak": sum(status[r["id"]] == "weak" for r in rules),
        "median_inputs_to_break": median(tries) if tries else None,
        "seconds_per_rule": round(sum(results[r["id"]].get("seconds", 0) for r in rules) / len(rules), 3),
        "cost_per_rule_usd": round(sum(results[r["id"]].get("cost_usd", 0) for r in rules) / len(rules), 6),
        "missed_ids": missed,
        "false_alarm_ids": [i for i in right if status[i] == "broken"],
    }


def share(part: int, whole: int) -> str:
    return f"{part} of {whole} ({100 * part / whole:.0f}%)" if whole else "0 of 0"


def table(scores: dict[str, dict]) -> str:
    """One Markdown table: a column for each version."""
    rows = {
        "False rules caught (recall)": lambda s: share(s["caught"], s["false_rules"]),
        "Right when it says wrong (precision)": lambda s: share(s["caught"], s["called_wrong"]),
        "False rules called supported": lambda s: len(s["supported_but_wrong_ids"]),
        "Missed, but a gap was named": lambda s: share(len(s["missed_but_warned_ids"]), len(s["missed_ids"])),
        "False alarms": lambda s: share(s["false_alarms"], s["true_rules"]),
        "Can't test": lambda s: share(s["cannot_test"], s["rules"]),
        "Weak": lambda s: share(s["weak"], s["rules"]),
        "Median inputs to find a break": lambda s: s["median_inputs_to_break"] or "–",
        "Seconds per rule": lambda s: s["seconds_per_rule"],
        "AI cost per rule": lambda s: f"${s['cost_per_rule_usd']:.6f}",
    }
    lines = ["| | " + " | ".join(scores) + " |", "|---" * (len(scores) + 1) + "|"]
    lines += [f"| {name} | " + " | ".join(str(show(s)) for s in scores.values()) + " |" for name, show in rows.items()]
    return "\n".join(lines)

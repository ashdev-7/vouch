"""The files that go into the pull request."""

import json
import re

import yaml

from core.values import to_json

LICENCE = "ADempiere, GPL v2, https://github.com/adempiere/adempiere"
MAX_QUOTED, MAX_CASES = 5, 20


def slug(title: str, rule_id) -> str:
    """Readable, and unique because of the id."""
    words = re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:50].strip("-")
    return f"{words or 'rule'}-{str(rule_id)[:8]}"


def oracle_verified(rule: dict) -> bool:
    """True only if the rule and every single result behind it came from Oracle."""
    return rule["database"] == "oracle" and rule["all_oracle"]


def rule_file(rule: dict) -> str:
    """rule: a row with its unit and decision. The AI title is only used for the file name."""
    front = {
        "id": str(rule["id"]),
        "unit": rule["unit"],
        "kind": rule["kind"],
        "when": rule["when_expr"],
        "target": rule["target"],
        "expect": rule["expect_expr"],
        "source": rule["source_path"],
        "commit": rule["commit_sha"],
        "lines": [[c["start"], c["end"]] for c in rule["cites"]],
        "evidence": {
            "tested_on": rule["tested_on"],
            "oracle_verified": oracle_verified(rule),
            "matching_inputs": rule["applicable"],
            "inputs_tried": rule["tries"],
            "verdict": rule["verdict"],
            "version": rule["version"],
        },
        "approved_by": rule["username"],
        "approver_role": rule["role"],
        "approved_on": rule["decided_at"].date().isoformat(),
    }
    if rule.get("tool"):
        front["written_by"], front["original_name"] = rule["tool"], rule["claim_name"]
    if rule["scope"]:
        front["scope"] = rule["scope"]
    if rule["domain"]:
        front["tested_domain"] = rule["domain"]
    if rule["not_tested"]:
        front["not_tested"] = rule["not_tested"]
    here = "" if oracle_verified(rule) else ", not checked on Oracle"
    limits = [f"- {one_line(text)}" for text in rule["not_tested"]]
    quoted = quote(rule["source_text"], rule["cites"])
    return "\n".join(
        [
            "---",
            yaml.safe_dump(front, sort_keys=False, allow_unicode=True).rstrip(),
            "---",
            "",
            one_line(rule["sentence"]),
            "",
            f"**Evidence:** no break found in {rule['applicable']} matching inputs, out of {rule['tries']} tried. "
            f"Tested on {rule['tested_on']}{here}. This is not a proof.",
            "",
            *([f"**Scope:** {one_line('. '.join(rule['scope']))}.", ""] if rule["scope"] else []),
            *(["**Not tested, so the rule could still be wrong here:**", "", *limits, ""] if limits else []),
            f"**Reason for approval:** {one_line(rule['reason'])}",
            "",
            "```sql",
            quoted,
            "```",
            "",
            f"Code: {LICENCE}",
            "",
        ]
    )


def one_line(text: str) -> str:
    """Text from a person, an AI or another tool must not add headings, images, links or mentions."""
    text = re.sub(r"([\\`*_\[\]<>#@|])", r"\\\1", " ".join(text.split()))
    return re.sub(r"(?i)\bwww\.", r"www\\.", text.replace("://", "\\://"))  # GitHub links bare addresses too


def quote(source: str, cites: list[dict]) -> str:
    """At most 5 lines of the original code."""
    lines, numbers = source.splitlines(), []
    for cite in cites:
        numbers += [n for n in range(cite["start"], cite["end"] + 1) if n not in numbers]
    return "\n".join(f"{n}: {lines[n - 1].strip()}" for n in sorted(numbers[:MAX_QUOTED])).replace("```", "'''")


def test_file(rule: dict, cases: list[tuple[dict, object]]) -> str:
    """cases: (input with today, expected value), simplest first."""
    data = {
        "rule": str(rule["id"]),
        "unit": rule["unit"],
        "target": rule["target"],
        "cases": [
            {"input": {k: to_json(v) for k, v in env.items()}, "expected": to_json(expected)}
            for env, expected in cases[:MAX_CASES]
        ],
    }
    return json.dumps(data, indent=2, ensure_ascii=False) + "\n"


def readme(run: dict, counts: dict[str, int], gaps: list[dict], on_oracle: bool) -> str:
    open_gaps = [g for g in gaps if g["resolution"] is None]
    unresolved = sum(n for status, n in counts.items() if status not in ("approved", "rejected"))
    explained = [
        f"## Behaviour that no rule explains: {len(open_gaps)}",
        "",
        *[f"- `{g['name']}`: {one_line(g['description'])} ({g['cases']} similar cases)" for g in open_gaps],
    ]
    if "retest" in run["config"]:
        explained = ["Approved rules, tested again. This run did not look for behaviour that no rule explains."]
    where = "against the original Oracle program"
    if not on_oracle:
        where = "on ADempiere's PostgreSQL port, **not on the original Oracle code**,"
    lines = [
        f"# Rules from run {str(run['id'])[:8]}",
        "",
        f"Each rule was tested {where} and approved by a person.",
        "",
        f"Tested on {run['config'].get('tested_on', 'an unnamed database')}.",
        "",
        "| | Rules |",
        "|---|---|",
        f"| Approved | {counts.get('approved', 0)} |",
        f"| Rejected | {counts.get('rejected', 0)} |",
        f"| Not decided | {unresolved} |",
        "",
        *explained,
        "",
        f"Code under test: {LICENCE}",
        "",
    ]
    return "\n".join(lines)

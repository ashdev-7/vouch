"""SPIKE: one AI extraction for a unit, then every rule through the attack loop.

Usage: python spikes/extract_once.py invoiceDiscount --db postgres|oracle
       python spikes/extract_once.py invoiceDiscount --show      (prints the prompt, needs no key)
The key is read from PRAMAN_LLM_KEY, never ANTHROPIC_API_KEY (PRD 25.3).
"""

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from typing import Literal

import anthropic
from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import catalog
from spikes.attack import Judge
from spikes.run_golden import connect, source_of

MODEL = "claude-haiku-5-5"
PRICE = {"input": 0.10, "output": 0.50, "cache_read": 0.01, "cache_write": 0.125}  # US dollars per million


class Cite(BaseModel):
    start: int
    end: int
    quote: str


class RuleOut(BaseModel):
    title: str
    kind: Literal["calculation", "condition", "status_change", "lookup"]
    when: str
    target: str
    expect: str
    cites: list[Cite]


class NotExpressible(BaseModel):
    description: str
    reason: str
    cites: list[Cite]


class ExtractOut(BaseModel):
    rules: list[RuleOut]
    not_expressible: list[NotExpressible]


def escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def signatures(unit: str) -> str:
    """The header of each called unit, up to its body, without comments."""
    item = next(u for u in catalog.units()["units"] if u["name"] == unit)
    found = []
    for name in item.get("needs", []):
        header = re.split(r"(?im)^\s*(?:as|is)\b", re.sub(r"(?s)/\*.*?\*/", "", source_of(name)))[0]
        found.append(re.sub(r"\s+", " ", header).strip())
    return "\n".join(found) or "none"


def changing_part(unit: str) -> str:
    harness = catalog.harnesses()[unit]
    variables = [
        f"{n}: {v['type']}, {v['label']}" + (", can be null" if v.get("nullable") else "")
        for n, v in harness["variables"].items()
    ]
    seen = [f"{n}: {o['type']}, {o['label']}" for n, o in harness["observe"].items()]
    code = "\n".join(f"{i}: {line}" for i, line in enumerate(source_of(unit).splitlines(), 1))
    return "\n".join(
        [
            f"<unit>{unit}: {harness['description']}</unit>",
            "<variables>",
            *variables,
            "</variables>",
            "<observable>",
            *seen,
            "error: Oracle error number",
            "</observable>",
            "<called_functions>",
            escape(signatures(unit)),
            "</called_functions>",
            "<code>",
            escape(code),
            "</code>",
        ]
    )


def bad_cite(rule: RuleOut, lines: list[str]) -> str | None:
    if not rule.cites:
        return "no citation"
    for cite in rule.cites:
        if not 1 <= cite.start <= cite.end <= len(lines):
            return f"lines {cite.start} to {cite.end} do not exist"
        quote, line = (" ".join(t.split()) for t in (cite.quote, lines[cite.start - 1]))
        if not quote or not line.startswith(quote):
            return f"quote does not match line {cite.start}"
    return None


def cost_of(usage) -> float:
    return (
        usage.input_tokens * PRICE["input"]
        + usage.output_tokens * PRICE["output"]
        + (usage.cache_read_input_tokens or 0) * PRICE["cache_read"]
        + (usage.cache_creation_input_tokens or 0) * PRICE["cache_write"]
    ) / 1_000_000


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("unit", choices=list(catalog.harnesses()))
    parser.add_argument("--db", default="postgres", choices=["postgres", "oracle"])
    parser.add_argument("--show", action="store_true")
    args = parser.parse_args()
    system = Path(__file__).with_name("extract-v1.txt").read_text(encoding="utf-8")
    user = changing_part(args.unit)
    if args.show:
        print(system, user, sep="\n")
        return 0

    client = anthropic.Anthropic(api_key=os.environ["PRAMAN_LLM_KEY"], timeout=120)
    start = time.perf_counter()
    reply = client.messages.parse(
        model=MODEL,
        max_tokens=16000,
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": user}],
        output_format=ExtractOut,
    )
    seconds, cost = time.perf_counter() - start, cost_of(reply.usage)
    if reply.stop_reason != "end_turn" or reply.parsed_output is None:
        print(f"unusable answer: {reply.stop_reason}")
        return 1
    found = reply.parsed_output
    print(
        f"{len(found.rules)} rules, {seconds:.1f} s, ${cost:.5f}, {reply.usage.output_tokens} output tokens"
    )

    lines, report = source_of(args.unit).splitlines(), []
    judge = Judge(connect(args.db), catalog.harnesses()[args.unit], source_of(args.unit))
    for rule in found.rules[:8]:
        problem = bad_cite(rule, lines)
        verdict = {"status": "cannot_test", "reason": problem} if problem else judge.test(rule.model_dump())
        report.append(rule.model_dump() | {"verdict": verdict})
        print(f"\n{verdict['status'].upper()}: {rule.title}\n  when {rule.when}")
        print(f"  {rule.target} = {rule.expect}\n  {verdict}")
    result = {
        "run_at": datetime.now().isoformat(timespec="seconds"),
        "unit": args.unit,
        "database": args.db,
        "model": reply.model,
        "prompt": "extract-v1",
        "seconds": round(seconds, 2),
        "cost_usd": round(cost, 6),
        "usage": reply.usage.model_dump(),
        "rules": report,
        "not_expressible": [n.model_dump() for n in found.not_expressible],
    }
    target = Path(__file__).parent / "results" / f"extract-{args.unit}-{args.db}.json"
    target.write_text(json.dumps(result, indent=1, default=str) + "\n", encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())

"""Ask the AI for the rules of one unit, and check each one (PRD 10.3 and 10.5)."""

import html
import re

from ai.client import AiClient
from ai.schemas import ExtractOut, RuleOut
from core.harness import Harness, catalogue, key_column, place, source_text, units
from core.judge import parse_rule
from core.language import CannotTest

MODEL, PROMPT, MAX_RULES = "claude-sonnet-5-6", "extract-v3", 14


def extract(ai: AiClient, harness: Harness, source: str, run_id, model: str = MODEL) -> ExtractOut:
    return ai.ask("extract", model, PROMPT, unit_text(harness, source), ExtractOut, run_id)


def escape(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def signatures(unit: str) -> str:
    """The header of each called unit, without comments and without its body."""
    needs, found = units()[unit].get("needs", []), []
    helpers = units()[unit].get("helpers", [])
    paths = [units()[n]["path"] for n in needs] + [catalogue()["helpers"][n]["path"] for n in helpers]
    for path in paths:
        text = re.sub(r"(?s)/\*.*?\*/|--[^\n]*", "", source_text(path))
        header = re.split(r"(?im)\b(?:as|is)\b\s*$|\b(?:as|is)\b(?=\s+\w+\s)", text)[0]
        found.append(re.sub(r"\s+", " ", header).strip())
    return "\n".join(found) or "none"


def facts(harness: Harness) -> list[str]:
    """What stays the same: which rows exist, by key, and what the rules are about at all."""
    fixed = [f"argument {n} = {v}" for n, v in harness.call.args.items() if not str(v).startswith("$")]
    changing = {v.set.split("@")[0].upper() for v in harness.variables.values() if v.set}
    spare = {place(item.set)[::3] for item in harness.spares.values() if item.new_row}
    for table, rows in harness.rows.items():
        for row in [row for row in rows if (table, row[key_column(table)]) not in spare]:
            kept = [f"{c} = {v}" for c, v in row.items() if f"{table}.{c}".upper() not in changing]
            fixed.append(f"{table}: {', '.join(kept)}")
    return fixed + [limit.about for limit in harness.not_tested if limit.effect == "scope"]


def unit_text(harness: Harness, source: str) -> str:
    """The changing part of the prompt. The fixed part comes first so that it can be cached."""
    variables = [
        f"{name}: {v.type}, {v.label}" + (", can be null" if v.nullable else "")
        for name, v in harness.variables.items()
    ]
    observable = [f"{name}: {o.type}, {o.label}" for name, o in harness.observe.items()]
    code = "\n".join(f"{number}: {line}" for number, line in enumerate(source.splitlines(), 1))
    return "\n".join(
        [
            f"<unit>{harness.unit}: {harness.description}</unit>",
            "<variables>", *variables, "</variables>",
            "<observable>", *observable, "error: Oracle error number, null for no error", "</observable>",
            "<fixed>", *facts(harness), "</fixed>",
            "<called_functions>", escape(signatures(harness.unit)), "</called_functions>",
            "<code>", escape(code), "</code>",
        ]
    )  # fmt: skip


def problem_with(rule: RuleOut, harness: Harness, source: str) -> str | None:
    """Why a rule cannot be tested, or None. Such a rule is stored with the reason, never dropped."""
    try:
        parse_rule(rule.model_dump(), harness)
    except CannotTest as error:
        return str(error)
    lines = source.splitlines()
    if not rule.cites:
        return "The rule does not say which lines it comes from"
    for cite in rule.cites:
        if not 1 <= cite.start <= cite.end <= len(lines):
            return f"Cited lines {cite.start} to {cite.end} do not exist"
        # The AI sees our escaped text, so it may quote &gt; where the file has >
        quote, line = (" ".join(text.split()) for text in (html.unescape(cite.quote), lines[cite.start - 1]))
        if len(quote) < min(8, len(line)) or quote not in line:
            return f"The quoted text does not match line {cite.start}"
    return None


def same_check(rule: RuleOut, harness: Harness) -> str:
    """Two rules with equal text here are duplicates, whatever their spacing."""
    try:
        parsed = parse_rule(rule.model_dump(), harness)
        return f"{parsed.when}|{parsed.target}|{parsed.expect}"
    except CannotTest:
        return f"{rule.when}|{rule.target}|{rule.expect}"


def usable(answer: ExtractOut, harness: Harness, source: str) -> list[tuple[RuleOut, str | None]]:
    """(rule, problem) without duplicates. Rules past the limit are kept but not tested."""
    seen, found = set(), []
    for rule in answer.rules:
        if (check := same_check(rule, harness)) in seen:
            continue
        seen.add(check)
        problem = problem_with(rule, harness, source)
        if len(found) >= MAX_RULES:
            problem = f"More than {MAX_RULES} rules were returned for this unit"
        found.append((rule, problem))
    return found

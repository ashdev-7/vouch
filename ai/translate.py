"""Turn another tool's rules into checks. The AI never sees the code, so it cannot hide a mistake in a rule."""

from ai.client import AiClient
from ai.extract import escape
from ai.schemas import CheckOut, Cite, ClaimOut, RuleOut, TranslateOut
from core.harness import Harness
from core.judge import parse_rule
from core.language import CannotTest

MODEL, PROMPT = "claude-sonnet-5-6", "translate-v1"
MISSING = "The AI gave no check for this rule"


def translate(ai: AiClient, harness: Harness, claims: list[dict], run_id) -> list[ClaimOut | None]:
    """One answer for each claim, in the same order. None if the AI left it out."""
    answer = ai.ask("translate", MODEL, PROMPT, claims_text(harness, claims), TranslateOut, run_id)
    by_number: dict[int, ClaimOut] = {}
    for item in answer.rules:
        by_number.setdefault(item.number, item)
    return [by_number.get(number) for number in range(1, len(claims) + 1)]


def claims_text(harness: Harness, claims: list[dict]) -> str:
    variables = [
        f"{name}: {v.type}, {v.label}, stands for {' and '.join(program_names(v))}"
        + (", can be null" if v.nullable else "")
        for name, v in harness.variables.items()
    ]
    observable = [f"{name}: {o.type}, {o.label}" for name, o in harness.observe.items()]
    fixed = [f"argument {n} = {v}" for n, v in harness.call.args.items() if not str(v).startswith("$")]
    for table, rows in harness.rows.items():
        changing = {v.set.split("@")[0].upper() for v in harness.variables.values() if v.set}
        for row in rows:
            kept = [f"{c} = {v}" for c, v in row.items() if f"{table}.{c}".upper() not in changing]
            fixed.append(f"{table}: {', '.join(kept)}")
    rules = [
        f'<rule number="{n}">\n{escape(c["name"])}\n{escape(c["wording"])}\n</rule>' for n, c in enumerate(claims, 1)
    ]
    return "\n".join(
        [
            f"<unit>{harness.unit}: {harness.description}</unit>",
            "<variables>", *variables, "</variables>",
            "<observable>", *observable, "error: Oracle error number, null for no error", "</observable>",
            "<fixed>", *fixed, "</fixed>",
            "<rules>", *rules, "</rules>",
        ]
    )  # fmt: skip


def program_names(variable) -> list[str]:
    names = [f"argument {variable.arg}"] if variable.arg else []
    return names + ([f"column {variable.set.split('@')[0]}"] if variable.set else [])


def as_rules(answer: ClaimOut | None, claim: dict, harness: Harness, source: str) -> list[tuple[RuleOut, str | None]]:
    """(rule, why it cannot be tested or None). Never empty, so that no claim disappears."""
    cites, found = cites_of(claim, source), []
    for check in answer.checks if answer else []:
        found.append((RuleOut(**check.model_dump(), cites=cites), problem_in(check, harness)))
    for item in answer.untranslated if answer else []:
        rule = RuleOut(title=item.description, kind="condition", when="", target="", expect="", cites=cites)
        found.append((rule, f"This part could not be turned into a check: {item.reason}"))
    if not found:
        rule = RuleOut(title=claim["name"], kind="condition", when="", target="", expect="", cites=cites)
        found.append((rule, MISSING))
    return found


def problem_in(check: CheckOut, harness: Harness) -> str | None:
    try:
        parse_rule(check.model_dump(), harness)
    except CannotTest as error:
        return str(error)
    return None


def cites_of(claim: dict, source: str) -> list[Cite]:
    """The lines that the other tool cited. Lines that do not exist are left out, and the page still names them."""
    lines, start, end = source.splitlines(), claim["line_start"], claim["line_end"]
    if not 1 <= start <= end <= len(lines):
        return []
    return [Cite(start=start, end=end, quote=" ".join(lines[start - 1].split())[:80])]

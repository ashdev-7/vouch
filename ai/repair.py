"""Ask the AI to correct a broken rule, and refuse a correction that only dodges the example (PRD 10.4)."""

from decimal import Decimal

from ai.client import AiClient
from ai.extract import unit_text
from ai.schemas import RepairOut, RuleOut
from core.harness import Harness
from core.inputs import constants
from core.language import evaluate, parse
from core.values import show

MODEL, PROMPT, MAX_REPAIRS = "claude-sonnet-5-6", "repair-v2", 2


def repair(ai: AiClient, harness: Harness, source: str, rule: dict, cases: list[dict], run_id) -> RepairOut:
    """rule: a row of the rule table. cases: [{input, expected, actual}] with Python values."""
    shown = []
    for case in cases[:3]:
        values = ", ".join(f"{name} = {show(value)}" for name, value in case["input"].items())
        shown.append(f"Input: {values}\nThe rule expected: {case['expected']}\nThe program gave: {case['actual']}")
    text = "\n".join(
        [
            unit_text(harness, source),
            "<rule>",
            f"title: {rule['title']}",
            f"when: {rule['when_expr']}",
            f"target: {rule['target']}",
            f"expect: {rule['expect_expr']}",
            "</rule>",
            "<failing_cases>",
            "\n\n".join(shown),
            "</failing_cases>",
        ]
    )
    return ai.ask("repair", MODEL, PROMPT, text, RepairOut, run_id, rule["id"])


def only_dodges(rule: RuleOut, cases: list[dict], harness: Harness, source: str) -> bool:
    """True if `when` names an exact failing value that the code never mentions."""
    known, names = constants(source), set(harness.variables) | {"today"}
    for node in parse(rule.when, names).find_data("cmp"):
        left, op, right = node.children
        for side, other in ((left, right), (right, left)):
            if side.data != "var" or str(op) not in ("==", "!=") or list(other.find_data("var")):
                continue
            value = evaluate(other, {})
            name = str(side.children[0])
            failing = any(case["input"].get(name) == value for case in cases)
            if failing and value not in known and not _in_text(value, source) and not _is_flag(name, harness, source):
                return True
    return False


def _is_flag(name: str, harness: Harness, source: str) -> bool:
    """The code often mentions only one side of a flag. IF valid = 'Y' makes valid == 'N' a fair condition too."""
    variable = harness.variables.get(name)
    return variable is not None and any(isinstance(v, str) and _in_text(v, source) for v in variable.values)


def _in_text(value, source: str) -> bool:
    return isinstance(value, str) and f"'{value}'" in source or isinstance(value, Decimal) and value == 0

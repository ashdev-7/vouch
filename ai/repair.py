"""Ask the AI once to correct a broken rule, and refuse a correction that only dodges the example (PRD 10.4).

If this is not enough, the agent in ai/investigate.py takes over.
"""

from decimal import Decimal

from ai.client import AiClient
from ai.extract import escape, unit_text
from ai.schemas import RepairOut, RuleOut
from core.harness import Harness, key_column
from core.language import evaluate, parse
from core.limits import constants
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
            f"title: {escape(rule['title'])}",
            f"when: {escape(rule['when_expr'])}",
            f"target: {rule['target']}",
            f"expect: {escape(rule['expect_expr'])}",
            "</rule>",
            "<failing_cases>",
            escape("\n\n".join(shown)),
            "</failing_cases>",
        ]
    )
    return ai.ask("repair", MODEL, PROMPT, text, RepairOut, run_id, rule["id"])


def only_dodges(rule: RuleOut, cases: list[dict], harness: Harness, source: str) -> bool:
    """True if `when` names an exact failing value that is not in the code and is not the key of a record."""
    keys = {row[key_column(table)] for table, rows in harness.rows.items() for row in rows}
    known, names = {*constants(source), *keys}, set(harness.variables) | {"today"}
    tree, pairs = parse(rule.when, names), []
    for left, op, right in (node.children for node in tree.find_data("cmp")):
        pairs += [(left, right), (right, left)] if str(op) in ("==", "!=") else []
    for node in [*tree.find_data("isin"), *tree.find_data("notin")]:
        pairs += [(node.children[0], item) for item in node.children[1:]]
    for side, other in pairs:
        if side.data != "var" or list(other.find_data("var")):
            continue
        value, name = evaluate(other, {}), str(side.children[0])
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

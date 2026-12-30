"""Turn a parsed check into the English sentence that the approver reads (PRD 9.4).

The AI never writes this sentence. In the check, every comparison with an empty value is false, also "is not".
Readers do not expect that, so the sentence says it wherever it decides something.
"""

from lark import Tree

from core.harness import Harness
from core.judge import ParsedRule
from core.language import evaluate, variables
from core.values import show

DATE_WORDS = {"==": "is", "!=": "is not", "<": "is before", "<=": "is on or before", ">": "is after",
              ">=": "is on or after"}  # fmt: skip
OTHER_WORDS = {"==": "is", "!=": "is not", "<": "is less than", "<=": "is at most", ">": "is more than",
               ">=": "is at least"}  # fmt: skip
SIGNS = {"+": "+", "-": "−", "*": "×", "/": "÷"}
DATE_CALLS = {"trunc_date", "add_days", "add_months", "first_of_month", "last_of_month"}
ONLY_DAYS = {"trunc_date", "days_between", "first_of_month", "last_of_month", "day_of_month", "weekday"}
WEEKDAYS = ("Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday")
SIMPLE = {"lit", "num", "str", "date", "null", "true", "false", "var"}


def sentence(rule: ParsedRule, harness: Harness) -> str:
    words = Words(harness, tested_for_empty(rule.when) | tested_for_empty(rule.expect))
    if rule.inert:
        about = "whether it stops with an error" if rule.target == "error" else harness.observe[rule.target].label
        result = f"{harness.variables[rule.inert].label} changes nothing: {about} stays the same"
    elif rule.target == "error":
        result = "the program finishes without an error"
        if rule.expect.data != "null":
            result = f"the program stops with error {words.text(rule.expect)}"
    else:
        result = f"{harness.observe[rule.target].label} is {words.text(rule.expect)}"
    if rule.when.data == "true":
        return f"Always, {result}."
    return f"When {words.text(rule.when)}, {result}."


def tested_for_empty(tree: Tree) -> set[str]:
    return {name for kind in ("isnull", "notnull") for node in tree.find_data(kind) for name in variables(node)}


class Words:
    def __init__(self, harness: Harness, tested: set[str] = frozenset()):
        """tested: variables that the rule itself asks about being empty, so that it needs no reminder."""
        self.harness, self.tested = harness, tested

    def can_be_empty(self, node: Tree) -> list[str]:
        """Labels of the values in this part that can be empty and that the rule does not ask about."""
        known = self.harness.variables
        names = [n for n in known if n in variables(node) - self.tested and known[n].nullable]
        return [known[name].label for name in names]

    def not_empty(self, node: Tree) -> str:
        return " and not empty" if self.can_be_empty(node) else ""

    def or_empty(self, node: Tree) -> str:
        labels = self.can_be_empty(node)
        return f"{self.either(labels)} is empty" if labels else ""

    def text(self, node: Tree) -> str:
        """Words for a node. `inner` puts brackets around anything that is not a single value."""
        kids = node.children
        match node.data:
            case "num" | "str" | "date" | "null" | "true" | "false":
                return show(evaluate(node, {}))
            case "var":
                name = str(kids[0])
                return name if name == "today" else self.harness.variables[name].label
            case "or_":
                return " or ".join(self.text(k) for k in kids)
            case "and_":
                return " and ".join(f"({self.text(k)})" if k.data == "or_" else self.text(k) for k in kids)
            case "neg":
                empty = self.or_empty(kids[0])
                return f"it is not true that ({self.text(kids[0])})" + (f", or {empty}" if empty else "")
            case "isnull":
                return f"{self.inner(kids[0])} is empty"
            case "notnull":
                return f"{self.inner(kids[0])} is not empty"
            case "isin" | "notin":
                verb, more = ("is", "") if node.data == "isin" else ("is not", self.not_empty(node))
                if days := self.weekdays(kids[0], kids[1:]):
                    return f"{self.inner(kids[0].children[1])} {verb} {self.either(days)}"
                return f"{self.inner(kids[0])} {verb} {self.either([self.text(k) for k in kids[1:]])}{more}"
            case "cmp":
                if str(kids[1]) in ("==", "!=") and (days := self.weekdays(kids[0], [kids[2]])):
                    return f"{self.inner(kids[0].children[1])} {OTHER_WORDS[str(kids[1])]} {days[0]}"
                words = DATE_WORDS if self.is_date(kids[0]) or self.is_date(kids[2]) else OTHER_WORDS
                more = self.not_empty(node) if str(kids[1]) == "!=" else ""
                return f"{self.side(kids[0])} {words[str(kids[1])]} {self.side(kids[2])}{more}"
            case "minus":
                return f"−{self.inner(kids[0])}"
            case "sum_" | "term":
                parts = [self.inner(kids[0], node.data)]
                for sign, kid in zip(kids[1::2], kids[2::2], strict=True):
                    parts += [SIGNS[str(sign)], self.inner(kid, node.data)]
                return " ".join(parts)
            case "call":
                return self.call(str(kids[0]), [k for k in kids[1:] if k is not None])
        raise ValueError(f"no words for {node.data}")

    def inner(self, node: Tree, parent: str = "") -> str:
        """Brackets where leaving them out could change the meaning. × and ÷ bind tighter than + and −."""
        plain = node.data in SIMPLE or (parent == "sum_" and node.data == "term")
        return self.text(node) if plain else f"({self.text(node)})"

    def side(self, node: Tree) -> str:
        """One side of a comparison. Only conditions and calls with commas need brackets."""
        text = self.text(node)
        return f"({text})" if "," in text and node.data not in SIMPLE else text

    def either(self, items: list[str]) -> str:
        return items[0] if len(items) == 1 else f"{', '.join(items[:-1])} or {items[-1]}"

    def weekdays(self, node: Tree, values: list[Tree]) -> list[str]:
        """'a Saturday' for each value, if the node is weekday(...) and the values are plain numbers 1 to 7."""
        if node.data != "call" or str(node.children[0]) != "weekday":
            return []
        numbers = [str(v.children[0]) if v.data == "num" else "" for v in values]
        return [f"a {WEEKDAYS[int(n) - 1]}" for n in numbers] if set(numbers) <= set("1234567") else []

    def is_date(self, node: Tree) -> bool:
        if node.data == "var":
            name = str(node.children[0])
            return name == "today" or self.harness.variables[name].type == "date"
        if node.data != "call":
            return node.data == "date"
        name, args = str(node.children[0]), [k for k in node.children[1:] if k is not None]
        if name in ("min", "max", "coalesce", "if"):
            return self.is_date(args[-1])
        return name in DATE_CALLS

    def call(self, name: str, args: list[Tree]) -> str:
        if name in ONLY_DAYS:  # these look at the day alone, so cutting the hour off first says nothing new
            args = [a.children[1] if a.data == "call" and str(a.children[0]) == "trunc_date" else a for a in args]
        inner = [self.inner(a) for a in args]
        first = inner[0]
        match name:
            case "round":
                places = self.text(args[1]) if len(args) == 2 else "0"
                return f"{self.text(args[0])}, rounded to {places} {'place' if places == '1' else 'places'}"
            case "abs":
                return f"{first} without its sign"
            case "floor":
                return f"{first} rounded down"
            case "min" | "max":
                pairs = {"min": ("smallest", "earliest"), "max": ("largest", "latest")}
                return f"the {pairs[name][self.is_date(args[0])]} of {', '.join(inner[:-1])} and {inner[-1]}"
            case "coalesce":
                return f"{first} (or {', or '.join(inner[1:])} if that is empty)"
            case "if":
                empty = self.or_empty(args[0])
                other = f"otherwise (also if {empty})" if empty else "otherwise"
                return f"{self.text(args[1])} if {self.text(args[0])}, {other} {self.text(args[2])}"
            case "trunc_date":
                return f"the day of {first}"
            case "add_days" | "add_months":
                unit = name[4:]
                names = [str(v.children[0]) for v in args[1].find_data("var")]
                has_unit = names and all(
                    n != "today" and self.harness.variables[n].label.endswith(unit) for n in names
                )
                unit = unit[:-1] if inner[1] == "1" else unit
                return f"{first} plus {inner[1]}{'' if has_unit else ' ' + unit}"
            case "days_between":
                return f"the number of days from {first} to {inner[1]}"
            case "first_of_month":
                return f"the first day of the month of {first}"
            case "last_of_month":
                return f"the last day of the month of {first}"
            case "day_of_month":
                return f"the day of the month of {first}"
            case "weekday":
                return f"the weekday number of {first} (Monday is 1)"
            case "concat":
                return " followed by ".join(inner)
        raise ValueError(f"no words for {name}")

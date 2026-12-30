"""The rule language (PRD 9): grammar, limits and evaluator. Nothing here ever calls eval()."""

from calendar import monthrange
from datetime import date, datetime, time, timedelta
from decimal import ROUND_FLOOR, ROUND_HALF_UP, Context, Decimal

from lark import Lark, Tree
from lark.exceptions import LarkError

GRAMMAR = r"""
?start: or_
?or_: and_ ("or" and_)*
?and_: not_ ("and" not_)*
?not_: "not" not_ -> neg | cmp
?cmp: sum_ (OP sum_)?
    | sum_ "is" "null" -> isnull
    | sum_ "is" "not" "null" -> notnull
    | sum_ "in" "(" lit ("," lit)* ")" -> isin
    | sum_ "not" "in" "(" lit ("," lit)* ")" -> notin
?sum_: term (ADD term)*
?term: unary (MUL unary)*
?unary: "-" unary -> minus | atom
?atom: lit | NAME -> var | FUNC "(" [or_ ("," or_)*] ")" -> call | "(" or_ ")"
lit: NUMBER -> num | STRING -> str | "date" STRING -> date
   | "null" -> null | "true" -> true | "false" -> false
FUNC.2: /(round|abs|min|max|floor|coalesce|if|trunc_date|add_days|add_months|days_between|first_of_month|last_of_month|day_of_month|weekday|concat|unaffected_by)(?=\s*\()/
OP: "==" | "!=" | "<=" | ">=" | "<" | ">"
ADD: "+" | "-"
MUL: "*" | "/"
NAME: /[a-z][a-z0-9_]*/
STRING: /'[^']*'/
NUMBER: /\d+(\.\d+)?/
%ignore /\s+/
"""  # noqa: E501
MAX_CHARS, MAX_NODES, MAX_DEPTH, MAX_TEXT = 500, 60, 8, 100
ARGS = {  # name: (fewest, most) arguments
    "round": (1, 2), "abs": (1, 1), "min": (2, 9), "max": (2, 9), "floor": (1, 1), "coalesce": (2, 9),
    "if": (3, 3), "trunc_date": (1, 1), "add_days": (2, 2), "add_months": (2, 2), "days_between": (2, 2),
    "first_of_month": (1, 1), "last_of_month": (1, 1), "day_of_month": (1, 1), "weekday": (1, 1),
    "concat": (2, 9), "unaffected_by": (1, 1),
}  # fmt: skip
ORACLE_NUMBER = Context(prec=40, rounding=ROUND_HALF_UP)
PARSER = Lark(GRAMMAR, parser="lalr")


class CannotTest(Exception):
    """The rule cannot be evaluated. The message is shown to the reviewer."""


def parse(text: str, names: set[str]) -> Tree:
    """Parse and check limits, names and argument counts."""
    if len(text) > MAX_CHARS:
        raise CannotTest(f"longer than {MAX_CHARS} characters")
    try:
        tree = PARSER.parse(text)
    except LarkError as error:
        raise CannotTest(f"not valid in the rule language: {str(error).splitlines()[0]}") from error
    for text_value in tree.scan_values(lambda v: getattr(v, "type", "") == "STRING"):
        if not text_value.isprintable() or len(text_value) > MAX_TEXT + 2:
            raise CannotTest(f"a text with line breaks, control characters or more than {MAX_TEXT} characters")
    nodes = list(tree.iter_subtrees())
    for node in nodes:  # the parser's own text type is slow to compare, and a rule is evaluated thousands of times
        node.data = str(node.data)
    if len(nodes) > MAX_NODES:
        raise CannotTest(f"more than {MAX_NODES} nodes")
    if _depth(tree) > MAX_DEPTH:
        raise CannotTest(f"more than {MAX_DEPTH} levels deep")
    if unknown := variables(tree) - names:
        raise CannotTest(f"unknown name: {', '.join(sorted(unknown))}")
    for node in nodes:
        if node.data == "call":
            name, args = _call(node)
            low, high = ARGS[name]
            if not low <= len(args) <= high:
                raise CannotTest(f"{name} got {len(args)} arguments")
    return tree


def unaffected_by(tree: Tree) -> str | None:
    """The variable in unaffected_by(x), which says that changing x alone never changes the result."""
    if tree.data == "call" and str(tree.children[0]) == "unaffected_by":
        return str(tree.children[1].children[0]) if tree.children[1].data == "var" else ""
    return None


def variables(tree: Tree) -> set[str]:
    return {str(node.children[0]) for node in tree.find_data("var")}


def _depth(node) -> int:
    if not isinstance(node, Tree):
        return 0
    return 1 + max((_depth(child) for child in node.children), default=0)


def _call(node: Tree) -> tuple[str, list]:
    return str(node.children[0]), [c for c in node.children[1:] if c is not None]


def number(value) -> Decimal:
    if isinstance(value, bool) or not isinstance(value, int | Decimal):
        raise CannotTest(f"expected a number, got {value!r}")
    return Decimal(value)


def whole(value) -> int:
    value = number(value)
    if value != value.to_integral_value():
        raise CannotTest(f"expected a whole number, got {value}")
    return int(value)


def day(value) -> date:
    if not isinstance(value, date):
        raise CannotTest(f"expected a date, got {value!r}")
    return value


def whole_day(value) -> date:
    """Without the time of day, if it has one."""
    value = day(value)
    return value.date() if isinstance(value, datetime) else value


def add_months(start: date, months: int) -> date:
    """Same as Oracle: the last day of a month maps to the last day of the target month."""
    index = start.year * 12 + start.month - 1 + months
    year, month = divmod(index, 12)
    if not 1 <= year <= 9999:
        raise CannotTest("date out of range")
    last = monthrange(year, month + 1)[1]
    is_last = start.day == monthrange(start.year, start.month)[1]
    return start.replace(year=year, month=month + 1, day=last if is_last else min(start.day, last))


def compare(left, op: str, right) -> bool:
    if left is None or right is None:
        return False
    kinds = [
        ("text" if isinstance(v, str) else "date" if isinstance(v, date) else type_name(v)) for v in (left, right)
    ]
    if kinds[0] != kinds[1]:
        raise CannotTest(f"cannot compare {kinds[0]} with {kinds[1]}")
    if isinstance(left, datetime) != isinstance(right, datetime):  # a date alone is midnight, as in Oracle
        left, right = (v if isinstance(v, datetime) else datetime.combine(v, time()) for v in (left, right))
    return {
        "==": left == right, "!=": left != right, "<": left < right,
        "<=": left <= right, ">": left > right, ">=": left >= right,
    }[op]  # fmt: skip


def type_name(value) -> str:
    return "true/false" if isinstance(value, bool) else "number"


def evaluate(node, env: dict):
    """Value of an expression. None is null."""
    try:
        return _evaluate(node, env)
    except (OverflowError, ArithmeticError) as error:
        raise CannotTest(f"cannot calculate: {type(error).__name__}") from error


def _evaluate(node, env):
    kids = node.children
    match node.data:
        case "num":
            return Decimal(kids[0])
        case "str":
            return str(kids[0])[1:-1] or None  # Oracle treats '' as null
        case "date":
            try:
                return date.fromisoformat(str(kids[0])[1:-1])
            except ValueError as error:
                raise CannotTest(f"not a date: {kids[0]}") from error
        case "null":
            return None
        case "true":
            return True
        case "false":
            return False
        case "var":
            value = env[str(kids[0])]
            return None if value == "" else value
        case "or_":
            return any([_evaluate(k, env) is True for k in kids])
        case "and_":
            return all(_evaluate(k, env) is True for k in kids)
        case "neg":
            return _evaluate(kids[0], env) is not True
        case "isnull":
            return _evaluate(kids[0], env) is None
        case "notnull":
            return _evaluate(kids[0], env) is not None
        case "isin":
            value = _evaluate(kids[0], env)
            return any(compare(value, "==", _evaluate(k, env)) for k in kids[1:])
        case "notin":  # as in Oracle: an empty value, or an empty item in the list, never matches
            value = _evaluate(kids[0], env)
            return all(compare(value, "!=", _evaluate(k, env)) for k in kids[1:])
        case "cmp":
            return compare(_evaluate(kids[0], env), str(kids[1]), _evaluate(kids[2], env))
        case "minus":
            value = _evaluate(kids[0], env)
            return None if value is None else -number(value)
        case "sum_" | "term":
            return _arithmetic(kids, env)
        case "call":
            if unaffected_by(node) is not None:
                raise CannotTest("unaffected_by(...) has no value of its own")
            return _function(*_call(node), env)
    raise CannotTest(f"unknown node {node.data}")


def _arithmetic(kids, env):
    total = _evaluate(kids[0], env)
    for op, kid in zip(kids[1::2], kids[2::2], strict=True):
        value = _evaluate(kid, env)
        if total is None or value is None:
            total = None
            continue
        left, right = number(total), number(value)
        if op == "/" and right == 0:
            raise CannotTest("division by zero")
        action = {"+": "add", "-": "subtract", "*": "multiply", "/": "divide"}[str(op)]
        total = getattr(ORACLE_NUMBER, action)(left, right)
    return total


def as_text(value) -> str:
    """How Oracle turns a value into text: 0.5 becomes '.5'."""
    if value is None or isinstance(value, str):
        return value or ""
    text = f"{number(value).normalize():f}"
    return text.replace("0.", ".", 1) if text.lstrip("-").startswith("0.") else text


def _function(name: str, nodes: list, env: dict):
    if name == "if":
        return _evaluate(nodes[1] if _evaluate(nodes[0], env) is True else nodes[2], env)
    if name == "coalesce":
        return next((v for v in (_evaluate(n, env) for n in nodes) if v is not None), None)
    args = [_evaluate(n, env) for n in nodes]
    if name == "concat":
        return "".join(as_text(a) for a in args) or None
    if any(a is None for a in args):
        return None
    match name:
        case "round":
            digits = whole(args[1]) if len(args) == 2 else 0
            return number(args[0]).quantize(Decimal(1).scaleb(-digits), ROUND_HALF_UP, ORACLE_NUMBER)
        case "abs":
            return abs(number(args[0]))
        case "floor":
            return number(args[0]).to_integral_value(ROUND_FLOOR)
        case "min" | "max":
            best = args[0]
            for other in args[1:]:
                if compare(other, "<" if name == "min" else ">", best):
                    best = other
            return best
        case "trunc_date":
            return whole_day(args[0])
        case "add_days":
            return day(args[0]) + timedelta(days=whole(args[1]))
        case "add_months":
            return add_months(day(args[0]), whole(args[1]))
        case "days_between":
            return Decimal((whole_day(args[1]) - whole_day(args[0])).days)
        case "first_of_month":
            return whole_day(args[0]).replace(day=1)
        case "last_of_month":
            return whole_day(args[0]).replace(day=monthrange(args[0].year, args[0].month)[1])
        case "day_of_month":
            return Decimal(day(args[0]).day)
        case "weekday":
            return Decimal(day(args[0]).isoweekday())  # Monday is 1, Sunday is 7
    raise CannotTest(f"unknown function {name}")

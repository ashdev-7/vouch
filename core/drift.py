"""Did the meaning change when an AI turned another tool's wording into a check? A comparison of words and signs.

It cannot understand a sentence, so it can only raise a doubt. A doubt never decides anything: every imported rule
needs a person who compares the two texts, and these are the places to look at first.
"""

import re

from lark import Tree

from core.decisions import arguments
from core.language import CannotTest, parse

# The longer phrases come first, so that "on or after" is not read as "after".
PHRASES = [
    (">=", r"on or after|or later|or more|at least|not before|no earlier than|no less than|not less than|minimum of"),
    ("<=", r"on or before|or earlier|or less|at most|not after|no later than|no more than|not more than|up to|within|"
           r"maximum of"),
    (">", r"after|later than|more than|greater than|exceeds?|above|older than"),
    ("<", r"before|earlier than|less than|fewer than|below|smaller than"),
]  # fmt: skip
OPPOSITE = {">": "<", "<": ">", ">=": "<=", "<=": ">="}
CONTEXT = re.compile(r"(?:an?|the|any|some|each|every)(?: [\w-]+){1,2}")  # "an invoice" sets the scene, no condition


def directions(wording: str) -> dict[str, str]:
    """{sign: the words that ask for it}."""
    text, found = wording.lower(), {}
    for sign, phrases in PHRASES:
        for match in re.finditer(rf"\b(?:{phrases})\b", text):
            found.setdefault(sign, match.group())
        text = re.sub(rf"\b(?:{phrases})\b", " ", text)
    return found


def signs(expressions: list[str]) -> set[str]:
    """The sign of every comparison, turned around if the variable stands on the right. min and max can be any."""
    found = set()
    for text in expressions:
        try:
            tree = read(text)
        except CannotTest:
            continue
        for node in tree.find_data("cmp"):
            sign = str(node.children[1])
            left_is_fixed = node.children[0].data != "var" and node.children[2].data == "var"
            found.add(OPPOSITE.get(sign, sign) if left_is_fixed else sign)
        if any(str(node.children[0]) in ("min", "max") and arguments(node) for node in tree.find_data("call")):
            found |= set(OPPOSITE)
    return found


def conditions(wording: str) -> int:
    """How many conditions the Given and When parts name. Parts that only set the scene do not count."""
    text = re.split(r"(?i)\bthen\b", wording)[0]
    parts = re.split(r"(?i)\bgiven\b|\bwhen\b|\band\b|[,;\n]", text)
    return sum(bool(p.strip()) and not CONTEXT.fullmatch(p.strip().lower()) for p in parts)


def read(text: str) -> Tree:
    return parse(text, set(re.findall(r"\w+", text)))  # which names exist was checked before


def tests_in(when: str) -> int:
    try:
        tree = read(when)
    except CannotTest:
        return 0
    return len(tree.children) if tree.data == "and_" else 1

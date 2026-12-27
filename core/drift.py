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


def directions(wording: str) -> dict[str, str]:
    """{sign: the words that ask for it}."""
    text = re.sub(r"\b(days?|weeks?|months?) (?:after|before)\b", r"\1", wording.lower())  # a distance, no order
    found = {}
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


def negation(wording: str) -> str | None:
    """A word like "no". Phrases of order such as "no later than" do not count."""
    text = wording.lower()
    for _, phrases in PHRASES:
        text = re.sub(rf"\b(?:{phrases})\b", " ", text)
    found = re.search(r"\b(?:no|not|never|none|without|cannot|\w+n't)\b", text)
    return found.group() if found else None


def read(text: str) -> Tree:
    return parse(text, set(re.findall(r"\w+", text)))  # which names exist was checked before

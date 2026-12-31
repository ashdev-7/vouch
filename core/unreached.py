"""Did our inputs reach every part of a rule? "At most 100%" says nothing if no input ever went above 100.

A rule can hold in 300 inputs and still be wrong in a part that no input used. Such a part is named, and the rule
is never called supported. inputs.py aims at the same places, so most rules have none.
"""

from lark import Tree

from core.decisions import PICKS, arguments, calls
from core.harness import Harness
from core.language import CannotTest, compare, evaluate
from core.render import Words

TESTS = ("cmp", "isin", "notin", "isnull", "notnull")


def unreached(when: Tree, expect: Tree, harness: Harness, matching: list[dict]) -> list[str]:
    """The parts of the rule that no matching input used, in words. matching: inputs, with `today`."""
    walk = _Walk(Words(harness))
    for node in when.find_data("or_"):
        walk.each_choice(node, matching)
    walk.visit(expect, matching, "")
    return list(dict.fromkeys(walk.found))


def parts(when: Tree, expect: Tree, matching: list[dict]) -> list[list[dict]]:
    """All matching inputs, then those of each part of the rule: each side of an "or", each half of an if(), and each
    value of a list. What all inputs together have shown may be missing in one part."""
    found = [matching]
    for tree in (when, expect):
        questions = [kid for node in tree.find_data("or_") for kid in node.children]
        questions += [Tree("cmp", [node.children[0], "==", item]) for node in tree.find_data("isin")
                      for item in node.children[1:]]  # fmt: skip
        found += [[env for value, env in _values(question, matching) if value is True] for question in questions]
        for node in calls(tree, "if"):
            answers = _values(arguments(node)[0], matching)
            found += [[env for value, env in answers if (value is True) is half] for half in (True, False)]
    return found


def _values(node: Tree, inputs: list[dict]) -> list[tuple]:
    """(value, input) for each input that gives this node a value."""
    found = []
    for env in inputs:
        try:
            found.append((evaluate(node, env), env))
        except CannotTest:
            continue
    return found


class _Walk:
    """Goes through the expected value and keeps only the inputs that really get to each part."""

    def __init__(self, words: Words):
        self.words, self.found = words, []

    def visit(self, node: Tree, inputs: list[dict], where: str) -> None:
        name = str(node.children[0]) if node.data == "call" else ""
        if name == "if":
            self.branch(node, inputs, where)
            return
        if node.data in TESTS:
            self.both_ways(node, inputs, where)
        elif name in PICKS:
            for kid in arguments(node):
                if not _picked(node, kid, inputs):
                    self.add(f"{self.words.text(kid)} decided: {self.words.text(node)}", where)
        elif name == "coalesce" and None not in [value for value, _ in _values(arguments(node)[0], inputs)]:
            self.add(f"{self.words.text(arguments(node)[0])} is empty", where)
        for kid in node.children:
            if isinstance(kid, Tree):
                self.visit(kid, inputs, where)

    def branch(self, node: Tree, inputs: list[dict], where: str) -> None:
        """The whole condition has to be true for one input, not each of its parts at some time."""
        condition, yes, no = arguments(node)
        taken = [env for value, env in _values(condition, inputs) if value is True]
        other = [env for value, env in _values(condition, inputs) if value is not True]
        words = self.words.text(condition)
        self.visit(condition, inputs, where)
        for choice in condition.find_data("or_"):
            self.each_choice(choice, taken, where)
        if taken:
            self.visit(yes, taken, f"{where}, in the part for {words}")
        else:
            self.add(words, where)
        if other:
            self.visit(no, other, f"{where}, in the part for not ({words})")
        else:
            self.found.append(f"No input where this is not so: {words}{where}")

    def each_choice(self, node: Tree, inputs: list[dict], where: str = "") -> None:
        for kid in node.children:
            if not any(value is True for value, _ in _values(kid, inputs)):
                self.add(self.words.text(kid), where)

    def both_ways(self, node: Tree, inputs: list[dict], where: str) -> None:
        answers = {value is True for value, _ in _values(node, inputs)}
        if True not in answers:
            self.add(self.words.text(node), where)
        if False not in answers:
            self.found.append(f"No input where this is not so: {self.words.text(node)}{where}")

    def add(self, what: str, where: str) -> None:
        self.found.append(f"No input where {what}{where}")


def _picked(node: Tree, choice: Tree, inputs: list[dict]) -> bool:
    """True if this choice of min or max was the only one that could win, at least once."""
    sign = PICKS[str(node.children[0])]
    for env in inputs:
        try:
            values = [evaluate(other, env) for other in arguments(node) if other is not choice]
            if all(compare(evaluate(choice, env), sign, value) for value in values):
                return True
        except CannotTest:
            continue
    return False

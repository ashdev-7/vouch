"""Did our inputs reach every part of a rule? "At most 100%" says nothing if no input ever went above 100.

A rule can hold in 300 inputs and still be wrong in a part that no input used. Such a part is named, and the rule
never gets high confidence. inputs.py aims at the same places, so most rules have none.
"""

from lark import Tree

from core.decisions import PICKS, arguments, calls
from core.harness import Harness
from core.language import CannotTest, compare, evaluate
from core.render import Words


def unreached(when: Tree, expect: Tree, harness: Harness, matching: list[dict]) -> list[str]:
    """The parts of the rule that no matching input used, in words. matching: inputs, with `today`."""
    words, found = Words(harness), []

    def seen(node: Tree) -> list:
        values = []
        for env in matching:
            try:
                values.append(evaluate(node, env))
            except CannotTest:
                continue
        return values

    def picked(node: Tree, choice: Tree) -> bool:
        """True if this choice of min or max was the only one that could win, at least once."""
        sign = PICKS[str(node.children[0])]
        for env in matching:
            try:
                values = [evaluate(other, env) for other in arguments(node) if other is not choice]
                if all(compare(evaluate(choice, env), sign, value) for value in values):
                    return True
            except CannotTest:
                continue
        return False

    for node in expect.iter_subtrees_topdown():
        if node.data in ("cmp", "isin", "notin", "isnull", "notnull"):
            answers = {value is True for value in seen(node)}
            if True not in answers:
                found.append(f"No input where {words.text(node)}")
            if False not in answers:
                found.append(f"No input where this is not so: {words.text(node)}")
    for node in calls(expect, *PICKS):
        found += [
            f"No input where {words.text(kid)} decided: {words.text(node)}"
            for kid in arguments(node)
            if not picked(node, kid)
        ]
    for node in calls(expect, "coalesce"):
        if None not in seen(arguments(node)[0]):
            found.append(f"No input where {words.text(arguments(node)[0])} is empty")
    for node in when.find_data("or_"):
        found += [f"No input where {words.text(kid)}" for kid in node.children if True not in seen(kid)]
    return list(dict.fromkeys(found))

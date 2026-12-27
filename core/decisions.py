"""Where a rule changes its mind: the comparisons, and the choices of min and max, inside its text."""

from collections.abc import Iterator
from decimal import Decimal

from lark import Tree

from core.harness import Harness
from core.language import CannotTest, evaluate, variables

PICKS = {"min": "<", "max": ">"}


def arguments(node: Tree) -> list[Tree]:
    return [kid for kid in node.children[1:] if kid is not None]


def calls(tree: Tree, *names: str) -> Iterator[Tree]:
    return (node for node in tree.find_data("call") if str(node.children[0]) in names)


def pairs(tree: Tree) -> Iterator[tuple[Tree, Tree]]:
    """Two values whose order decides something: a comparison, or two choices of min or max."""
    for node in tree.find_data("cmp"):
        yield node.children[0], node.children[2]
    for node in calls(tree, *PICKS):
        first, *rest = arguments(node)
        yield from ((first, other) for other in rest)


def parts(condition: Tree) -> list[Tree]:
    return [part for kid in condition.children for part in parts(kid)] if condition.data == "and_" else [condition]


def branches(tree: Tree, path: tuple[Tree, ...] = ()) -> Iterator[list[Tree]]:
    """For each side of each `if`, everything that must be true at once to get there."""
    if tree.data == "call" and str(tree.children[0]) == "if":
        condition, yes, no = arguments(tree)
        yield from branches(condition, path)
        for side, node in ((condition, yes), (Tree("neg", [condition]), no)):
            here = (*path, *parts(side))
            yield list(here)
            yield from branches(node, here)
    else:
        for kid in tree.children:
            if isinstance(kid, Tree):
                yield from branches(kid, path)


def turning_points(trees: list[Tree], harness: Harness, env: dict) -> Iterator[tuple[str, Decimal]]:
    """(variable, value) where two numbers become equal, for example grand_total * 2 and 50000 at 25000.

    It draws a straight line through two points, so it can miss when a rule bends. `unreached` then says so.
    """
    for left, right in (pair for tree in trees for pair in pairs(tree)):
        for name in sorted((variables(left) | variables(right)) & set(harness.variables)):
            if not isinstance(env[name], Decimal):
                continue
            try:
                now, then = (
                    evaluate(left, env | {name: env[name] + step}) - evaluate(right, env | {name: env[name] + step})
                    for step in (0, 1000)
                )
                if now != then:
                    yield name, round(env[name] - now * 1000 / (then - now), 6)
            except (CannotTest, ArithmeticError, TypeError):  # dates, texts and empty values have no line
                continue

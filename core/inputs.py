"""Choose inputs that are likely to break a rule (PRD 11.1)."""

import random
import re
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from itertools import combinations, product

from lark import Tree

from core.harness import Harness, base_case, fits_column, resolve
from core.language import CannotTest, evaluate
from core.sources import blank_comments

LIMIT, PAIR_SHARE = 300, 0.7
PYTHON_TYPES = {"number": Decimal, "date": date, "text": str}


def constants(source: str) -> list:
    """Numbers and dates written in the code, without the comments."""
    code = blank_comments(source)
    dates = [date.fromisoformat(d) for d in re.findall(r"'(\d{4}-\d\d-\d\d)'", code)]
    numbers = [Decimal(n) for n in re.findall(r"(?<![\w.'-])\d+(?:\.\d+)?(?![\w.'-])", code)]
    return list(dict.fromkeys(numbers + dates))


def boundaries(trees: list[Tree], harness: Harness, env: dict, today: date) -> Iterator[dict]:
    """For 'variable < something', try something, one step below and one step above."""
    for tree in trees:
        for node in tree.find_data("cmp"):
            left, _, right = node.children
            for side, other in ((left, right), (right, left)):
                if side.data != "var" or str(side.children[0]) not in harness.variables:
                    continue
                name = str(side.children[0])
                variable = harness.variables[name]
                try:
                    edge = evaluate(other, env | {"today": today})
                    values = _near(edge, variable)
                except (CannotTest, OverflowError):
                    continue
                for value in values:
                    if fits_column(variable, value):
                        yield env | {name: value}


def _near(edge, variable) -> list:
    if isinstance(edge, bool) or not isinstance(edge, PYTHON_TYPES[variable.type]):
        return []
    if isinstance(edge, Decimal):
        return [edge, edge - variable.step, edge + variable.step]
    if isinstance(edge, date):
        return [edge, edge - timedelta(days=1), edge + timedelta(days=1)]
    return [edge]


def choices(harness: Harness, source: str, today: date, use_constants: bool = True) -> dict[str, list]:
    """Other values to try for each variable, without its base value."""
    base, extra, found = base_case(harness, today), constants(source) if use_constants else [], {}
    for name, variable in harness.variables.items():
        options = [resolve(v, today) for v in variable.values]
        options += [None] if variable.nullable else []
        options += [c for c in extra if isinstance(c, PYTHON_TYPES[variable.type])]
        found[name] = [v for v in dict.fromkeys(options) if v != base[name] and fits_column(variable, v)]
    return found


def generate(
    harness: Harness,
    trees: list[Tree],
    source: str,
    today: date,
    seed: int,
    limit: int = LIMIT,
    targeted: bool = True,
) -> list[dict]:
    """At most `limit` different inputs, simplest first. The same seed always gives the same list.

    targeted=False leaves out boundaries and code constants. That is version V1 in the evals.
    """
    base = base_case(harness, today)
    options = choices(harness, source, today, use_constants=targeted)
    found: dict[tuple, dict] = {}

    def add(env: dict, cap: int = limit) -> None:
        if len(found) < cap:
            found.setdefault(tuple(env.values()), env)

    def add_with_edges(env: dict) -> None:
        add(env)
        if targeted:
            for near in boundaries(trees, harness, env, today):
                add(near)

    add_with_edges(base)
    for name, values in options.items():
        for value in values:
            add_with_edges(base | {name: value})
    rng = random.Random(seed)
    pairs = [base | {a: x, b: y} for a, b in combinations(options, 2) for x, y in product(options[a], options[b])]
    rng.shuffle(pairs)
    for env in pairs:
        add(env, int(limit * PAIR_SHARE))
    for _ in range(limit * 10):
        if len(found) >= limit:
            break
        add_with_edges({name: rng.choice([base[name], *values]) for name, values in options.items()})
    return list(found.values())

"""Choose inputs that are likely to break a rule (PRD 11.1)."""

import random
import re
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from itertools import combinations, product

from lark import Tree

from core.decisions import turning_points
from core.harness import Harness, Variable, base_case, fits_column, resolve
from core.language import CannotTest, evaluate, variables
from core.sources import blank_comments

LIMIT, PAIR_SHARE = 300, 0.7
EDGE_SHARE, AIMED_PAIR_SHARE = 0.4, 0.5  # the rest are mixtures of many changes that all meet the rule's condition
SENSIBLE = 10**9  # a larger number would fail for its size, not for the rule
HALF_CENT = Decimal("0.005")
PYTHON_TYPES = {"number": Decimal, "date": date, "text": str}


def constants(source: str) -> list:
    """Numbers and dates written in the code, without the comments."""
    code = blank_comments(source)
    dates = [date.fromisoformat(d) for d in re.findall(r"'(\d{4}-\d\d-\d\d)'", code)]
    numbers = [Decimal(n) for n in re.findall(r"(?<![\w.'-])\d+(?:\.\d+)?(?![\w.'-])", code)]
    return list(dict.fromkeys(numbers + dates))


def boundaries(trees: list[Tree], harness: Harness, env: dict, today: date) -> Iterator[dict]:
    """For 'variable < something', try something, one step below and one step above. For lists, each item."""
    for tree in trees:
        for node in [*tree.find_data("isin"), *tree.find_data("notin")]:
            name = str(node.children[0].children[0]) if node.children[0].data == "var" else ""
            for value in [evaluate(item, {}) for item in node.children[1:]] if name in harness.variables else []:
                variable = harness.variables[name]
                if isinstance(value, PYTHON_TYPES[variable.type]) and fits_column(variable, value):
                    yield env | {name: value}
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
    for name, point in turning_points(trees, harness, env | {"today": today}):
        variable = harness.variables[name]
        for value in _near(point, variable) if abs(point) < SENSIBLE else []:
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


def extremes(variable: Variable) -> list:
    """Values far from the listed ones, because a limit can be anywhere: below nothing, 10 times and 1,000 times the
    largest one. For codes, every code that the old system knows."""
    if variable.type == "text":
        return list(variable.codes)
    if variable.type != "number" or variable.is_id:
        return []
    top = max([abs(Decimal(v)) for v in [variable.base, *variable.values] if v is not None] or [Decimal(1)]) or 1
    return [Decimal(-1), Decimal(0), Decimal(top * 10), Decimal(top * 1000)]


def choices(harness: Harness, source: str, today: date, use_constants: bool = True) -> dict[str, list]:
    """Other values to try for each variable, without its base value. use_constants=False is V1 in the evals."""
    base, extra, found = base_case(harness, today), constants(source) if use_constants else [], {}
    for name, variable in harness.variables.items():
        options = [resolve(v, today) for v in variable.values]
        options += [None] if variable.nullable else []
        options += extremes(variable) if use_constants else []
        # At a limit in the code, both sides often give the same result. One step past it shows the difference.
        options += [near for c in extra for near in _near(c, variable)]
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

    trees: the rule's condition first, then its expected value. Empty when no rule is being tested.
    targeted=False leaves out boundaries, code constants and aiming at the condition. That is version V1 in the evals.
    """
    base = base_case(harness, today)
    options = choices(harness, source, today, use_constants=targeted)
    found: dict[tuple, dict] = {}

    def add(env: dict, cap: int = limit) -> None:
        if len(found) < cap:
            found.setdefault(tuple(env.values()), env)

    def add_with_edges(env: dict, cap: int = limit) -> None:
        add(env)
        if targeted:
            for near in boundaries(trees, harness, env, today):
                add(near, cap)

    add_with_edges(base)
    for name, values in options.items():
        for value in values:
            add_with_edges(base | {name: value}, int(limit * EDGE_SHARE) if trees else limit)
    rng = random.Random(seed)
    pairs = [base | {a: x, b: y} for a, b in combinations(options, 2) for x, y in product(options[a], options[b])]
    rng.shuffle(pairs)
    for env in pairs:
        add(env, int(limit * (AIMED_PAIR_SHARE if targeted and trees else PAIR_SHARE)))
    if targeted and trees:
        for env in aimed(trees, harness, options, base, today, rng, limit * 3):
            if len(found) >= limit:
                break
            add(env)
    for _ in range(limit * 10):
        if len(found) >= limit:
            break
        add_with_edges({name: rng.choice([base[name], *values]) for name, values in options.items()})
    return list(found.values())


def aimed(
    trees: list[Tree],
    harness: Harness,
    options: dict[str, list],
    base: dict,
    today: date,
    rng: random.Random,
    count: int,
) -> Iterator[dict]:
    """Inputs that meet the rule's condition while everything else is mixed. This finds breaks that need several
    unusual values at once, which single changes and pairs never reach."""
    when = trees[0]
    env = reach(when, harness, options, base, today)
    if env is None:
        return
    for name, variable in harness.variables.items():  # each extreme for certain, and once at a limit of the rule
        for value in extremes(variable):
            far = env | {name: value}
            if fits_column(variable, value) and evaluate_safely(when, far, today):
                yield far
                edges = [e for e in boundaries(trees, harness, far, today) if evaluate_safely(when, e, today)]
                yield from edges if value == -1 else rng.sample(edges, min(1, len(edges)))
    for _ in range(count):
        for name in rng.sample(list(options), len(options)):
            declared = [resolve(v, today) for v in harness.variables[name].values]
            values = [base[name], *(declared if declared and rng.random() < 0.7 else options[name])]
            changed = env | {name: rng.choice(values)}
            if evaluate_safely(when, changed, today):
                env = changed
        yield env
        for edges in (boundaries(trees, harness, env, today), rounding_edges(trees, harness, env, today)):
            if near := [e for e in edges if evaluate_safely(when, e, today)]:
                yield rng.choice(near)


def rounding_edges(trees: list[Tree], harness: Harness, env: dict, today: date) -> Iterator[dict]:
    """For round(something), make `something` nothing, or half a cent. Old code often treats tiny amounts as zero."""
    calls = [node for tree in trees[1:] for node in tree.find_data("call") if str(node.children[0]) == "round"]
    for inner in [node.children[1] for node in calls]:
        for name in sorted(variables(inner) & set(harness.variables)):
            if not isinstance(env[name], Decimal):
                continue
            try:
                now, then = (evaluate(inner, env | {"today": today, name: env[name] + n}) for n in (0, 1))
                if now is None or then is None or now == then:
                    continue
                for goal in (Decimal(0), HALF_CENT, -HALF_CENT):
                    value = env[name] + (goal - now) / (then - now)
                    if value == round(value, 4) and fits_column(harness.variables[name], value):
                        yield env | {name: value}
            except (CannotTest, ArithmeticError):
                continue


def reach(when: Tree, harness: Harness, options: dict[str, list], base: dict, today: date) -> dict | None:
    """Meet the parts of an `and` one after the other, by changing up to two of the variables that each part names."""
    parts, env = when.children if when.data == "and_" else [when], base
    for number, part in enumerate(parts):
        done = parts[: number + 1]
        names = [n for n in sorted(variables(part)) if n in options]
        edges = {name: [e[name] for e in boundaries([part], harness, env, today)] for name in names}
        values = {name: list(dict.fromkeys([env[name], *edges[name], *options[name]])) for name in names}
        tries = [env, *(env | {a: x} for a in names for x in values[a])]
        tries += [env | {a: x, b: y} for a, b in combinations(names, 2) for x, y in product(values[a], values[b])]
        env = next((e for e in tries if all(evaluate_safely(p, e, today) for p in done)), None)
        if env is None:
            return None
    return env


def evaluate_safely(when: Tree, env: dict, today: date) -> bool:
    try:
        return evaluate(when, env | {"today": today}) is True
    except CannotTest:
        return False

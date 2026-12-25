"""SPIKE: PRD section 11: generate inputs, judge, confirm three times, shrink."""

import random
import re
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from itertools import combinations, product

from scripts import catalog
from scripts.sources import blank_comments
from spikes.rule_language import CannotTest, evaluate, parse, variables
from spikes.runners import Outcome, fits_column

LIMIT, ENOUGH, PAIR_SHARE = 300, 20, 0.7


def exact(value, today: date):
    value = catalog.resolve(value, today)
    return Decimal(value) if isinstance(value, int) and not isinstance(value, bool) else value


def base_case(harness: dict, today: date) -> dict:
    return {name: exact(v["base"], today) for name, v in harness["variables"].items()}


def constants(source: str) -> list:
    """Numbers and dates written in the code, without the comments."""
    code = blank_comments(source)
    dates = [date.fromisoformat(d) for d in re.findall(r"'(\d{4}-\d\d-\d\d)'", code)]
    numbers = [Decimal(n) for n in re.findall(r"(?<![\w.'-])\d+(?:\.\d+)?(?![\w.'-])", code)]
    return list(dict.fromkeys(numbers + dates))


def boundaries(trees: list, harness: dict, env: dict, today: date) -> Iterator[dict]:
    """For 'variable < something', try something, one step below and one step above."""
    for tree in trees:
        for node in tree.find_data("cmp"):
            left, _, right = node.children
            for side, other in ((left, right), (right, left)):
                if side.data != "var":
                    continue
                name = str(side.children[0])
                variable = harness["variables"].get(name)
                if variable is None:
                    continue
                try:
                    edge = evaluate(other, env | {"today": today})
                except CannotTest:
                    continue
                if isinstance(edge, Decimal) and variable["type"] == "number":
                    step = Decimal(variable.get("step", 1))
                    near = [edge, edge - step, edge + step]
                elif isinstance(edge, date) and variable["type"] == "date":
                    near = [edge, edge - timedelta(days=1), edge + timedelta(days=1)]
                else:
                    near = [edge] if isinstance(edge, str) and variable["type"] == "text" else []
                for value in near:
                    if fits_column(variable, value):
                        yield env | {name: value}


def generate(harness: dict, trees: list, source: str, today: date, seed: int, limit: int = LIMIT) -> list[dict]:
    """At most `limit` different inputs, simplest first. The same seed gives the same list."""
    base = base_case(harness, today)
    kinds = {"number": Decimal, "date": date, "text": str}
    found: dict[tuple, dict] = {}

    def add(env: dict, cap: int = limit) -> None:
        if len(found) < cap:
            found.setdefault(tuple(env.values()), env)

    choices = {}
    for name, variable in harness["variables"].items():
        options = [exact(v, today) for v in variable["values"]]
        options += [None] if variable.get("nullable") else []
        options += [c for c in constants(source) if isinstance(c, kinds[variable["type"]])]
        choices[name] = [v for v in dict.fromkeys(options) if v != base[name] and fits_column(variable, v)]

    add(base)
    for env in boundaries(trees, harness, base, today):
        add(env)
    for name, options in choices.items():
        for value in options:
            changed = base | {name: value}
            add(changed)
            for env in boundaries(trees, harness, changed, today):
                add(env)
    rng = random.Random(seed)
    pairs = [
        base | {a: x, b: y}
        for a, b in combinations(choices, 2)
        for x, y in product(choices[a], choices[b])
    ]
    rng.shuffle(pairs)
    for env in pairs:
        add(env, int(limit * PAIR_SHARE))
    for _ in range(limit * 10):
        if len(found) >= limit:
            break
        env = {name: rng.choice([base[name], *options]) for name, options in choices.items()}
        add(env)
        for near in boundaries(trees, harness, env, today):
            add(near)
    return list(found.values())


def agrees(expected, outcome: Outcome, target: str, harness: dict) -> bool:
    if target == "error":
        code = outcome.error if outcome.kind == "app_error" else None
        return (None if expected is None else int(expected)) == code
    if outcome.kind != "ok":
        return False
    actual, spec = outcome.values[target], harness["observe"][target]
    if expected is None or actual is None:
        return expected is None and actual is None
    if type(expected) is not type(actual):
        raise CannotTest(f"the rule gives {type(expected).__name__}, the program {type(actual).__name__}")
    if isinstance(expected, Decimal):
        return abs(expected - actual) <= Decimal(spec.get("tolerance", 0))
    return expected == actual


class Judge:
    """Tests rules for one unit. Results are shared between rules through the cache."""

    def __init__(self, runner, harness: dict, source: str):
        self.runner, self.harness, self.source = runner, harness, source
        self.today = runner.today()
        self.cache: dict[tuple, Outcome] = {}
        self.runs = 0

    def run(self, env: dict, fresh: bool = False) -> Outcome:
        key = tuple(env.values())
        if fresh or key not in self.cache:
            self.runs += 1
            outcome = self.runner.run(self.harness, env)
            if outcome.kind == "env_error":
                raise RuntimeError(f"sandbox at fault: {outcome.detail}")
            self.cache.setdefault(key, outcome)
            return outcome
        return self.cache[key]

    def test(self, rule: dict, seed: int = 1) -> dict:
        names = set(self.harness["variables"]) | {"today"}
        try:
            if rule["target"] not in self.harness["observe"] and rule["target"] != "error":
                raise CannotTest(f"unknown target {rule['target']}")
            when, expect = parse(rule["when"], names), parse(rule["expect"], names)
            return self._attack(rule, when, expect, seed)
        except CannotTest as error:
            return {"status": "cannot_test", "reason": str(error), "tries": 0, "applicable": 0}

    def _attack(self, rule: dict, when, expect, seed: int) -> dict:
        target = rule["target"]

        def fails(env: dict) -> bool:
            full = env | {"today": self.today}
            if evaluate(when, full) is not True:
                return False
            return not agrees(evaluate(expect, full), self.run(env), target, self.harness)

        inputs = generate(self.harness, [when, expect], self.source, self.today, seed)
        applicable = 0
        for tried, env in enumerate(inputs, 1):
            if evaluate(when, env | {"today": self.today}) is not True:
                continue
            applicable += 1
            if not fails(env):
                continue
            first = self.run(env)
            if not all(self.run(env, fresh=True).same_as(first) for _ in range(2)):
                return {"status": "unstable", "tries": tried, "applicable": applicable, "input": env}
            small = self.shrink(env, fails)
            outcome = self.run(small)
            base = base_case(self.harness, self.today)
            return {
                "status": "broken", "tries": tried, "applicable": applicable,
                "changed": {k: v for k, v in small.items() if v != base[k]},
                "expected": evaluate(expect, small | {"today": self.today}),
                "actual": outcome.values.get(target) if outcome.kind == "ok" else outcome.detail,
            }  # fmt: skip
        varied = {n for n in variables(when) if len({e[n] for e in inputs if n in e}) > 1}
        status = "held" if applicable >= ENOUGH else "weak"
        return {"status": status, "tries": len(inputs), "applicable": applicable, "varied": sorted(varied)}

    def shrink(self, env: dict, fails) -> dict:
        """Put changed values back to normal, one at a time, while the rule still fails."""
        base = base_case(self.harness, self.today)
        changed = True
        while changed:
            changed = False
            for name, normal in base.items():
                if env[name] != normal and fails(candidate := env | {name: normal}):
                    env, changed = candidate, True
        return env

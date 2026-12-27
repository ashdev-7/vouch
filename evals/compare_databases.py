"""Does ADempiere's PostgreSQL version do the same as its Oracle version? Same inputs, both databases.

The public site tests on PostgreSQL, so this says how far its results can be trusted for the Oracle code.
Error numbers are not compared, because PostgreSQL has none: both must only stop with an error.
Usage: python evals/compare_databases.py [inputs per unit]   (needs both databases)
Writes evals/results/compare-databases.json. Exits 1 if a unit differs and postgres/sandbox.py does not say so.
"""

import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.harness import Harness, base_case, fits_column, harnesses, source_text, units
from core.inputs import generate
from core.judge import Outcome
from core.values import show
from evals.tester import connect, save
from postgres.build import FILES
from postgres.sandbox import DIFFERS

KEPT = 5  # differing inputs written down for each unit


def same(a: Outcome, b: Outcome, harness: Harness) -> bool:
    """As strict as the judge: numbers may differ by the tolerance of the harness file, which is 0 by default."""
    if a.kind != b.kind:
        return False
    for name, spec in harness.observe.items() if a.kind == "ok" else ():
        x, y = a.values[name], b.values[name]
        if spec.type == "number" and x is not None and y is not None:
            if abs(x - y) > spec.tolerance:
                return False
        elif x != y:
            return False
    return True


def words(outcome: Outcome) -> str:
    if outcome.kind != "ok":
        return f"{outcome.kind}: {outcome.detail}"
    return ", ".join(f"{name} is {show(value)}" for name, value in outcome.values.items())


def edges(harness: Harness, today: date) -> list[dict]:
    """Values that neither side was built for: month ends, below zero, three decimals, and nothing at all."""
    odd = {
        "date": [date(2026, 1, 31), date(2026, 2, 28), date(2026, 4, 30), date(2028, 2, 29)],
        "number": [Decimal("-1"), Decimal("-0.005"), Decimal("10.125"), Decimal("1234.555")],
        "text": [],
    }
    flags = [(n, v) for n, variable in harness.variables.items() if variable.type == "text" for v in variable.values]
    starts = [base_case(harness, today)]
    starts += [starts[0] | {name: value} for name, value in flags]
    found = {}
    for start in starts:
        for name, variable in harness.variables.items():
            values = [] if variable.is_id else odd[variable.type]
            for value in [*values, *([None] if variable.nullable else [])]:
                if fits_column(variable, value):
                    env = start | {name: value}
                    found[tuple(env.values())] = env
    return list(found.values())


def compare(harness: Harness, oracle, postgres, count: int) -> dict:
    (left, today), (right, other_day) = oracle.sandbox(harness.unit), postgres.sandbox(harness.unit)
    if today != other_day:
        sys.exit("The two databases are on different days. Run it again")
    inputs = generate(harness, [], source_text(units()[harness.unit]["path"]), today, 1, count)
    inputs = list({tuple(env.values()): env for env in [*inputs, *edges(harness, today)]}.values())
    different = []
    for env in inputs:
        a, b = left.run(env, today), right.run(env, today)
        if not same(a, b, harness):
            different.append({"input": env, "oracle": words(a), "postgres": words(b)})
    return {"unit": harness.unit, "inputs": len(inputs), "different": len(different), "examples": different[:KEPT]}


def main(count: int) -> int:
    oracle, postgres = connect("oracle"), connect("postgres")
    found = [compare(h, oracle, postgres, count) for name, h in harnesses().items() if name in FILES]
    for unit in found:
        print(f"{unit['unit']:22} {unit['inputs'] - unit['different']} of {unit['inputs']} the same")
        for case in unit["examples"][:1]:
            print(f"      {case}")
    now = datetime.now().isoformat(timespec="seconds")
    save("compare-databases", {"run_at": now, "only_on_oracle": sorted(set(harnesses()) - set(FILES)), "units": found})
    total, wrong = sum(u["inputs"] for u in found), sum(u["different"] for u in found)
    units_wrong = [u["unit"] for u in found if u["different"]]
    hidden = set(units_wrong) - set(DIFFERS)
    if hidden:
        print(f"Not declared in postgres/sandbox.py: {', '.join(sorted(hidden))}")
    print(
        f"{total - wrong} of {total} inputs gave the same result. Units that differ: {', '.join(units_wrong) or 'none'}"
    )
    return int(bool(hidden))


if __name__ == "__main__":
    sys.exit(main(int(sys.argv[1]) if len(sys.argv) > 1 else 300))

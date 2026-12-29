"""What a rule may know about one input: the columns of the record that the program really reads.

"The currency's precision" is the precision of the currency that was asked for. If that currency does not exist, the
program finds nothing, so the rule has to see an empty value as well. A harness file says it with `of: currency_id`,
or with `of: {COLUMN: argument, ...}` if several arguments pick the record, as two currencies pick a rate.
"""

from datetime import date

from core.harness import Harness, Variable, key_column, place, resolve


def links(variable: Variable) -> dict[str, str]:
    """Column of the record -> the argument that it must be equal to."""
    if isinstance(variable.of, str):
        return {key_column(place(variable.set)[0]): variable.of}
    return variable.of or {}


def picks(variable: Variable) -> set[str]:
    return set(links(variable).values())


def seen(harness: Harness, env: dict) -> dict:
    return env | {name: _value(harness, env, name) for name, v in harness.variables.items() if v.of}


def _value(harness: Harness, env: dict, name: str):
    """The same column of the record that is asked for. Another variable may set it, or a row of the harness file."""
    table, column, key_name, _ = place(harness.variables[name].set)
    wanted = {spot: env[argument] for spot, argument in links(harness.variables[name]).items()}
    row = next((r for r in harness.rows[table] if all(r.get(spot) == value for spot, value in wanted.items())), None)
    if row is None or None in wanted.values():
        return None
    for other, variable in harness.variables.items():
        if variable.set == f"{table}.{column.name}@{row[key_name]}":
            return env[other]
    return resolve(row.get(column.name), date.min)

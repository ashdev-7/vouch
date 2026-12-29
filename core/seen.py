"""What a rule may know about one input: the columns of the record that the program really reads.

"The currency's precision" is the precision of the currency that was asked for. If that currency does not exist, the
program finds nothing, so the rule has to see an empty value as well. A harness file says it with `of: currency_id`.
"""

from datetime import date

from core.harness import Harness, key_column, place, resolve


def seen(harness: Harness, env: dict) -> dict:
    return env | {name: _value(harness, env, name) for name, v in harness.variables.items() if v.of}


def _value(harness: Harness, env: dict, name: str):
    """The same column of the record that is asked for. Another variable may set it, or a row of the harness file."""
    table, column = place(harness.variables[name].set)[:2]
    asked = env[harness.variables[name].of]
    if asked is None:
        return None
    for other, variable in harness.variables.items():
        if variable.set == f"{table}.{column.name}@{asked:f}":
            return env[other]
    rows = [row for row in harness.rows[table] if row[key_column(table)] == asked]
    return resolve(rows[0].get(column.name), date.min) if rows else None

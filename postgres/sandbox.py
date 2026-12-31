"""The same interface as oracle/sandbox.py, on ADempiere's own PostgreSQL version of the functions.

Used where there is no Oracle, such as the public site. It is other code than the Oracle version, so every
result names the database, and evals/compare_databases.py compares the two.
"""

import re
import time
from datetime import date
from functools import cache

import psycopg
from psycopg import errors

from core.harness import Harness, everything_called, place, source_text
from core.judge import NO_NUMBER, DayChanged, Outcome, SandboxFault, Verdict
from core.names import plain
from core.rows import by_row
from core.sources import blank_comments
from core.values import tidy

TIME_LIMIT_MS = 5000
# Where ADempiere's two versions are known to differ. Shown with every rule of the unit, which then needs a tick.
DIFFERS = {
    "invoiceOpen": "Tested on PostgreSQL, which rounds as the currency says. The Oracle code rounds to 2 places",
    "paymentTermDueDays": "Tested on PostgreSQL. For fixed-day terms the Oracle code can stop "
    "with an error when a value is empty, and it moves month ends differently",
    "nextidfunc": "Tested on PostgreSQL. The Oracle code also saves the new number at once, so it cannot be undone",
}
# The inputs where that happens. A rule about the Oracle code can be right there although PostgreSQL disagrees.
WHERE_IT_DIFFERS = {"paymentTermDueDays": lambda env: env["due_fixed"] == "Y"}
PORT_ONLY = (
    "PostgreSQL gave another result here, in a place where it is known to differ from the Oracle code. So this rule "
    "may still be right, and only a test on Oracle can tell"
)


def only_the_port(unit: str, verdict: Verdict) -> bool:
    """Is the rule broken only where the two versions are known to differ? Then nobody knows if it is wrong."""
    differs = WHERE_IT_DIFFERS.get(unit)
    broke = [check.env for check in verdict.checks if not check.match]
    return bool(differs and verdict.status == "broken" and broke and all(differs(env) for env in broke))


# What Vouch itself put in the place of something else. Not a known difference, but the approver has to know it.
STAND_INS = {
    "add_months": "The Oracle code uses ADD_MONTHS. On PostgreSQL Vouch's own version stands in for it, because "
    "ADempiere's does not move a month end to a month end",
    "sysdate": "The code asks for today. Here that is the day in UTC, and on Oracle the day of the server",
}
CASTS = {"number": "numeric", "date": "timestamptz", "text": "varchar"}


@cache
def calls(unit: str, name: str) -> bool:
    """Does the Oracle code of this unit, or code that it reaches, use this built-in function?"""
    texts = [blank_comments(source_text(path), strings=True) for path in everything_called(unit)]
    return any(re.search(rf"(?i)\b{name}\b", text) for text in texts)


def one_update(harness: Harness, names: tuple[str, ...]) -> tuple[dict, str]:
    """All values of one input in a single message, because most of the time went into waiting for answers.

    Returns the rows it changes (see by_row), and SQL that counts how many of them it found."""
    places = by_row(harness, names)
    updates = [
        f"u{n} AS (UPDATE {plain(table)} SET {', '.join(f'{plain(c)} = %s' for c in columns.values())} "  # noqa: S608
        f"WHERE {plain(key_name)} = %s RETURNING 1)"
        for n, ((table, key_name, _), columns) in enumerate(places.items())
    ]
    counts = ", ".join(f"(SELECT count(*) FROM u{n})" for n in range(len(places)))  # noqa: S608
    return places, f"WITH {', '.join(updates)} SELECT {counts}"


class PostgresSandbox:
    """One unit's use of the test database. Not shared between threads."""

    name = "postgres"

    def __init__(self, url: str, harness: Harness):
        self.harness = harness
        self.differs = [DIFFERS[harness.unit]] if harness.unit in DIFFERS else []
        self.notes = [note for name, note in STAND_INS.items() if calls(harness.unit, name)]
        # A whole number must arrive as an integer here, because this one function declares it so.
        self.casts = CASTS | ({"number": "integer"} if harness.unit == "nextidfunc" else {})
        self.updates: dict[tuple, tuple[dict, str]] = {}  # names that an input sets -> how to write them
        try:
            self.db = psycopg.connect(
                url, connect_timeout=15, options=f"-c timezone=UTC -c statement_timeout={TIME_LIMIT_MS}"
            )
        except psycopg.OperationalError as error:
            raise SandboxFault("the test database did not answer") from error

    def close(self) -> None:
        self.db.close()

    def verify(self) -> None:
        """Nothing to compare: a function cannot commit in PostgreSQL, so the rollback undoes everything."""

    def today(self) -> date:
        try:
            return self.db.execute("SELECT current_date").fetchone()[0]
        finally:
            self.db.rollback()

    def run(self, env: dict, today: date) -> Outcome:
        """Set the variables, call the unit, read the results, roll back. A timeout is tried once more."""
        day = None
        for _ in range(2):
            start = time.perf_counter()
            try:
                outcome, day = self._attempt(env)
            except errors.QueryCanceled:
                outcome = Outcome("timeout")
            except (errors.SyntaxErrorOrAccessRuleViolation, errors.OperationalError) as error:
                raise SandboxFault(str(error)) from error
            except errors.Error as error:
                outcome = Outcome("app_error", error=NO_NUMBER, detail=str(error).splitlines()[0])
            finally:
                if not self.db.closed:
                    self.db.rollback()
            outcome.duration_ms = round((time.perf_counter() - start) * 1000)
            if outcome.kind != "timeout":
                break
        if (day or self.today()) != today:
            raise DayChanged
        return outcome

    def _attempt(self, env: dict) -> tuple[Outcome, date]:
        """The date comes with the result, so that it needs no second question to the database."""
        if (names := tuple(env)) not in self.updates:
            self.updates[names] = one_update(self.harness, names)
        places, update = self.updates[names]
        if places:
            values = [value for (*_, key), set_ in places.items() for value in (*(env[n] for n in set_), key)]
            changed = self.db.execute(update, values).fetchone()
            if any(rows != 1 for rows in changed):
                missing = next(spot for spot, rows in zip(places, changed, strict=True) if rows != 1)
                raise SandboxFault(f"{missing[0]} {missing[2]} is missing")
        marks, args = [], []
        for value in self.harness.call.args.values():
            kind = "number"
            if isinstance(value, str) and value.startswith("$"):
                kind, value = self.harness.variables[value[1:]].type, env[value[1:]]
            marks.append(f"%s::{self.casts[kind]}")
            args.append(value)
        call = f"SELECT {plain(self.harness.call.function)}({', '.join(marks)}), current_date"  # noqa: S608
        result, day = self.db.execute(call, args).fetchone()
        seen = {}
        for target, spec in self.harness.observe.items():
            if spec.from_ == "return":
                seen[target] = tidy(result)
            else:
                table, column, key_name, key = place(spec.from_)
                sql = f"SELECT {plain(column.name)} FROM {plain(table)} WHERE {plain(key_name)} = %s"  # noqa: S608
                seen[target] = tidy(self.db.execute(sql, [key]).fetchone()[0], padded=column.type == "CHAR")
        return Outcome("ok", seen), day

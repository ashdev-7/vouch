"""Run one input against the old program and undo everything it did (PRD 12.3 and 12.4)."""

import hashlib
import time
from datetime import date
from decimal import Decimal
from itertools import count

import oracledb

from core.harness import Harness, key_column, model, place
from core.judge import DayChanged, Outcome, ResetMismatch, SandboxFault
from core.names import plain
from core.rows import by_row
from core.values import tidy
from oracle.pool import OraclePool

CHECK_EVERY = 25
APP_ERRORS = {1403, 1422, 1476, 6502, 6503, 1839, 1840, 1841, 1843, 1847, 1858, 1861}
TYPES = {"number": Decimal, "date": oracledb.DB_TYPE_DATE, "text": oracledb.DB_TYPE_VARCHAR}


def sort_error(error: oracledb.Error) -> Outcome:
    """PRD 11.3. Anything we do not recognise counts as our fault, never as a broken rule."""
    info = error.args[0]
    code, full = getattr(info, "code", 0), getattr(info, "full_code", "")
    # If the driver cannot stop a slow call, it closes the connection. That is still a timeout.
    gave_up = full == "DPY-4011" and "socket timed out while" in str(info)
    if full in ("DPY-4024", "DPI-1067") or code == 1013 or gave_up:
        return Outcome("timeout", detail=full or "ORA-01013")
    if 20000 <= code <= 20999 or code in APP_ERRORS:
        return Outcome("app_error", error=code, detail=str(info).splitlines()[0])
    return Outcome("env_error", error=code, detail=str(info).splitlines()[0])


def one_update(harness: Harness, names: tuple[str, ...]) -> tuple[dict, str]:
    """All values of one input in a single message. With one message for each value, most of the time was waiting.

    Returns the rows it changes (see by_row), and a PL/SQL block that stops if one of them is missing."""
    places, parts, spot = by_row(harness, names), [], count(1)
    for (table, key_name, key), columns in places.items():
        values = ", ".join(f"{plain(column)} = :{next(spot)}" for column in columns.values())
        parts.append(
            f"UPDATE {plain(table)} SET {values} WHERE {plain(key_name)} = :{next(spot)}; "  # noqa: S608
            f"IF SQL%ROWCOUNT <> 1 THEN RAISE_APPLICATION_ERROR(-20999, '{table} {key} is missing'); END IF;"
        )
    return places, f"BEGIN {' '.join(parts)} END;"


def read_one(table: str, column: str, key: str) -> str:
    return f"SELECT {plain(column)} FROM {plain(table)} WHERE {plain(key)} = :1"  # noqa: S608


def read_all(table: str, columns: list[str], order: str) -> str:
    return f"SELECT {', '.join(map(plain, columns))} FROM {plain(table)} ORDER BY {plain(order)}"  # noqa: S608


def put_back(table: str) -> tuple[str, str]:
    """Empty a table, and fill it from the copy that was made when it was built."""
    return f"DELETE FROM {plain(table)}", f"INSERT INTO {plain(table)} SELECT * FROM {plain('PB_' + table)}"  # noqa: S608


class Sandbox:
    """One unit's use of the test database. Not shared between threads."""

    name = "oracle"
    differs = notes = ()  # it runs the code that is shown

    def __init__(self, pool: OraclePool, harness: Harness):
        self.pool, self.harness = pool, harness
        self.connection = pool.acquire()
        self.connection.outputtypehandler = exact_numbers
        self.count = 0
        self.updates: dict[tuple, tuple[dict, str]] = {}  # names that an input sets -> how to write them
        self.base = self.checksum("PB_")

    def close(self) -> None:
        """Never fails, so that it cannot hide the error that came before."""
        try:
            self.connection.rollback()
            self.connection.close()
        except oracledb.Error:
            self.pool.drop(self.connection)  # already lost, and it must not go back to the pool

    def today(self) -> date:
        with self.connection.cursor() as cursor:
            cursor.execute("SELECT TRUNC(SYSDATE) FROM dual")
            return cursor.fetchone()[0].date()

    def run(self, env: dict, today: date) -> Outcome:
        """One attempt. A timeout is tried once more."""
        outcome = self._attempt(env)
        if outcome.kind == "timeout":
            outcome = self._attempt(env)
        if outcome.kind == "env_error":
            raise SandboxFault(outcome.detail)
        if self.today() != today:
            raise DayChanged
        self.count += 1
        if self.harness.reset == "restore" or self.count % CHECK_EVERY == 0:
            self.verify()
        return outcome

    def verify(self) -> None:
        if self.checksum() != self.base:
            raise ResetMismatch("the test data could not be restored")

    def _attempt(self, env: dict) -> Outcome:
        restoring, start = self.harness.reset == "restore", time.perf_counter()
        try:
            with self.connection.cursor() as cursor:
                self._set_up(cursor, env, restoring)
                outcome = self._call(cursor, env)
        except oracledb.Error as error:
            outcome = sort_error(error)
        outcome.duration_ms = round((time.perf_counter() - start) * 1000)
        self._undo(restoring, outcome.kind == "timeout")
        return outcome

    def _set_up(self, cursor, env: dict, restoring: bool) -> None:
        """An error here is always ours, so it must not look like the program's own error."""
        try:
            if restoring:
                self._restore(cursor)
            if (names := tuple(env)) not in self.updates:
                self.updates[names] = one_update(self.harness, names)
            places, update = self.updates[names]
            if places:
                values = [value for (*_, key), set_ in places.items() for value in (*(env[n] for n in set_), key)]
                cursor.execute(update, values)
            if restoring:
                # An autonomous transaction cannot see uncommitted rows, and could wait for them for ever.
                self.connection.commit()
        except oracledb.Error as error:
            if sort_error(error).kind == "timeout":
                raise
            raise SandboxFault(f"set-up failed: {error}") from error

    def _call(self, cursor, env: dict) -> Outcome:
        call, observe = self.harness.call, self.harness.observe
        args = {
            name: env[value[1:]] if isinstance(value, str) and value.startswith("$") else value
            for name, value in call.args.items()
        }
        try:
            outs = {name: cursor.var(TYPES[kind]) for name, kind in call.out.items()}
            result = None
            if call.function:
                kind = next(o.type for o in observe.values() if o.from_ == "return")
                result = cursor.callfunc(call.function, TYPES[kind], keyword_parameters=args)
            else:
                cursor.callproc(call.procedure, keyword_parameters=args | outs)
        except oracledb.Error as error:
            return sort_error(error)
        seen = {}
        for target, spec in observe.items():
            if spec.from_ == "return":
                seen[target] = tidy(result)
            elif spec.from_.startswith("out."):
                seen[target] = tidy(outs[spec.from_[4:]].getvalue())
            else:
                table, column, key_name, key = place(spec.from_)
                cursor.execute(read_one(table, column.name, key_name), [key])
                seen[target] = tidy(cursor.fetchone()[0], padded=column.type == "CHAR")
        return Outcome("ok", seen)

    def _undo(self, restoring: bool, timed_out: bool) -> None:
        try:
            if timed_out:
                self.pool.drop(self.connection)  # the database rolls back a dropped session
                self.connection = self.pool.acquire()
                self.connection.outputtypehandler = exact_numbers
            else:
                self.connection.rollback()
            if restoring:
                with self.connection.cursor() as cursor:
                    self._restore(cursor)
                self.connection.commit()
        except oracledb.Error as error:
            raise ResetMismatch(f"reset failed: {error}") from error

    def _restore(self, cursor) -> None:
        for table in self.harness.tables:
            key_column(table)  # raises unless the table is in the model file
            for statement in put_back(table):
                cursor.execute(statement)

    def checksum(self, prefix: str = "") -> str:
        """SHA-256 over all rows of the listed tables, in key order."""
        digest = hashlib.sha256()
        with self.connection.cursor() as cursor:
            for table in self.harness.tables:
                names = [c.name for c in model()[table] if c.type not in ("CLOB", "BLOB")]
                cursor.execute(read_all(prefix + table, names, key_column(table)))
                for row in cursor:
                    digest.update(repr((table, [_plain(v) for v in row])).encode())
        return digest.hexdigest()


def _plain(value) -> str:
    return str(value.normalize()) if isinstance(value, Decimal) else str(value)


def exact_numbers(cursor, metadata):
    if metadata.type_code is oracledb.DB_TYPE_NUMBER:
        return cursor.var(Decimal, arraysize=cursor.arraysize)
    return None

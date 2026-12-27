"""One function in the user's own Oracle database. The same idea as target.py, with Oracle's data dictionary.

Two things keep the user's data safe. The function is called from a query in a read-only transaction, where Oracle
itself refuses changes. And code that could get around that (its own transaction, SQL built while it runs, code we
cannot see) is refused before anything runs.
"""

import re
import time
from collections import defaultdict
from dataclasses import dataclass
from datetime import date
from urllib.parse import unquote, urlsplit

import oracledb

from connector.target import KINDS, NotPossible, Target, argument_names
from core.harness import Harness
from core.judge import DayChanged, Outcome, SandboxFault
from core.sources import blank_comments
from core.values import tidy
from oracle.sandbox import exact_numbers, sort_error

DRIVER_ERROR = oracledb.Error
CALL_LIMIT_MS, DICTIONARY_LIMIT_MS = 5000, 60_000
# Oracle's types under the names that target.py knows. A DATE has a time of day, as a timestamp does in PostgreSQL.
TYPES = {
    "NUMBER": "numeric", "FLOAT": "numeric", "BINARY_INTEGER": "integer", "DATE": "timestamp without time zone",
    "VARCHAR2": "character varying", "CHAR": "character",
}  # fmt: skip
BINDS = {"number": oracledb.DB_TYPE_NUMBER, "date": oracledb.DB_TYPE_DATE, "text": oracledb.DB_TYPE_VARCHAR}
# The only packages of Oracle that tested code may use. The last one is empty. Oracle adds it when it compiles.
HARMLESS = {"STANDARD", "DBMS_STANDARD", "DBMS_OUTPUT", "SYS_STUB_FOR_PURITY_ANALYSIS"}
READABLE = ("TABLE", "VIEW", "MATERIALIZED VIEW", "SYNONYM")
CAN_SAVE = re.compile(
    r"(?i)\b(autonomous_transaction|execute\s+immediate|dbms_sql|open\s+[\w.]+\s+for(?!\s+(?:select|with)\b))"
)
CHANGES = re.compile(r"(?i)(?<!\.)\b(insert|update|delete|merge|commit|rollback)\b")
CHANGE_REFUSED = {1456, 14551, 14552, 14553}
OWNERS = "SELECT username FROM all_users WHERE oracle_maintained = 'N'"
ARGUMENTS = f"""
SELECT owner, package_name, object_name, overload, position, argument_name, data_type, in_out FROM all_arguments
WHERE data_level = 0 AND owner IN ({OWNERS}) ORDER BY owner, package_name, object_name, overload, position
"""  # noqa: S608 (constants)
SOURCES = f"SELECT owner, name, type, text FROM all_source WHERE owner IN ({OWNERS}) ORDER BY owner, name, type, line"  # noqa: S608, E501
DEPENDENCIES = f"""
SELECT owner, name, referenced_type, referenced_owner, referenced_name, referenced_link_name FROM all_dependencies
WHERE owner = 'PUBLIC' OR owner IN ({OWNERS})
"""  # noqa: S608 (constants)


@dataclass
class Dictionary:
    """(owner, name) -> the source, and what it refers to. Code that this user may not read has no source here."""

    sources: dict[tuple[str, str], str]
    uses: dict[tuple[str, str], list[tuple]]  # (type, owner, name, database link)


def address(url: str) -> dict:
    """oracle://user:password@host:1521/service"""
    parts = urlsplit(url)
    if not (parts.username and parts.password and parts.hostname and parts.path.strip("/")):
        raise NotPossible("Write the address as oracle://user:password@host:1521/service")
    dsn = f"{parts.hostname}:{parts.port or 1521}{parts.path}"
    return {"user": unquote(parts.username), "password": unquote(parts.password), "dsn": dsn}


def connect(url: str) -> oracledb.Connection:
    db = oracledb.connect(**address(url), tcp_connect_timeout=15)
    db.outputtypehandler = exact_numbers
    with db.cursor() as cursor:
        cursor.execute("SELECT COUNT(*) FROM session_privs WHERE privilege IN ('UPDATE ANY TABLE', 'ALTER SYSTEM')")
        if cursor.fetchone()[0]:
            db.close()
            raise NotPossible("This database user is an administrator. Use one that may only run and read")
    return db


def is_alive(db: oracledb.Connection) -> bool:
    try:
        db.ping()
        return True
    except oracledb.Error:
        return False


def functions(db: oracledb.Connection) -> dict[str, Target]:
    db.call_timeout = DICTIONARY_LIMIT_MS
    with db.cursor() as cursor:
        parts, uses, grouped = defaultdict(dict), defaultdict(list), defaultdict(list)
        for owner, name, kind, text in cursor.execute(SOURCES):
            parts[owner, name][kind] = parts[owner, name].get(kind, "") + text
        for owner, name, *use in cursor.execute(DEPENDENCIES):
            uses[owner, name].append(tuple(use))
        cursor.execute(ARGUMENTS)
        columns = [column.name.lower() for column in cursor.description]
        for row in cursor:
            row = dict(zip(columns, row, strict=True))
            grouped[row["owner"], row["package_name"], row["object_name"], row["overload"]].append(row)
    db.rollback()
    # Of a package we need the body. Its head alone does not show what it does.
    sources = {key: "\n".join(p.values()) for key, p in parts.items() if "PACKAGE" not in p or "PACKAGE BODY" in p}
    known = Dictionary(sources, uses)
    found = [describe(rows, known) for rows in grouped.values() if any(row["position"] == 0 for row in rows)]
    return {target.name: target for target in found}


def describe(rows: list[dict], known: Dictionary) -> Target:
    """rows: the function's own lines of ALL_ARGUMENTS. Position 0 is the result."""
    first, arguments = rows[0], [row for row in rows if row["position"] > 0]
    result = next(row for row in rows if row["position"] == 0)
    path = [part for part in (first["owner"], first["package_name"], first["object_name"]) if part]
    start = (first["owner"], first["package_name"] or first["object_name"])
    reads, texts, problem = reach(start, known)
    code = blank_comments(texts, strings=True)
    types = [TYPES.get(row["data_type"], row["data_type"]) for row in arguments]
    unknown = [kind for kind in types if kind not in KINDS]
    if result["data_type"] not in TYPES:
        problem = f"It returns {result['data_type']}, not one simple value"
    elif unknown:
        problem = f"Arguments of type {', '.join(unknown)} are not supported"
    elif not arguments:
        problem = "It has no arguments, so there is nothing to vary"
    elif any(row["in_out"] != "IN" for row in arguments):
        problem = "It has OUT arguments, so a query cannot call it"
    elif first["overload"]:
        problem = "The package has several functions with this name"
    names = argument_names([row["argument_name"] or "" for row in arguments], len(arguments))
    call, source = ".".join(f'"{part}"' for part in path), known.sources.get(start, "")
    returns, gaps = TYPES.get(result["data_type"], result["data_type"]), untested(reads, code, types, bool(path[2:]))
    return Target(".".join(path), call, source, types, names, returns, problem, reads, gaps, texts)


def reach(start: tuple[str, str], known: Dictionary) -> tuple[list[str], str, str | None]:
    """Tables and views behind the function, all code that it can run, and why it must not run."""
    seen, waiting, reads, texts, problem = {start}, [("FUNCTION", *start, None)], set(), "", None
    while waiting:
        kind, owner, name, link = waiting.pop()
        if link:
            problem = problem or f"It uses {name} in another database, which we cannot see into"
        elif kind in ("TABLE", "VIEW", "MATERIALIZED VIEW"):
            if name != "DUAL":
                reads.add(f"{owner}.{name}")
        elif kind == "SEQUENCE":
            problem = problem or f"It uses the sequence {name}, and a number taken from it is saved at once"
        elif kind not in READABLE and kind != "NON-EXISTENT" and not (owner == "SYS" and name in HARMLESS):
            text = known.sources.get((owner, name))
            if text is None:
                problem = problem or f"It uses {owner}.{name}, whose code this user cannot read"
            texts += "\n" + (text or "")
        for use in known.uses.get((owner, name), []) if owner != "SYS" else []:
            if use[1:3] not in seen:
                seen.add(use[1:3])
                waiting.append(use)
    if found := CAN_SAVE.search(blank_comments(texts, strings=True)):
        problem = problem or f"Its code uses {found.group().upper()}, which could save changes"
    return sorted(reads), texts, problem


def untested(reads: list[str], code: str, types: list[str], in_package: bool) -> list[str]:
    gaps = [f"The rows of {name} were not changed. Only what the database holds now was tested" for name in reads]
    if re.search(r"(?i)\b(sysdate|systimestamp|current_date|current_timestamp|localtimestamp)\b", code):
        gaps.append("The code uses the current date or time. It was tested only today")
    if re.search(r"(?i)\b(sys_context|userenv|user|uid)\b", code):
        gaps.append("The code reads a setting or the user name. Only one was tested")
    if any(kind.startswith("timestamp") for kind in types):
        gaps.append("Only midnight was tested. Dates here have no time of day")
    if re.search(r"(?i)\b(into|no_data_found)\b", code):
        gaps.append(
            "If a row is missing, a query gets an empty result and a program gets an error. Vouch uses a query"
        )
    if CHANGES.search(code):
        gaps.append("Some of this code changes data. That part was blocked, and its own error handling could hide it")
    if in_package:
        gaps.append("A package can remember values between calls. All calls were made in one session")
    return gaps


class TargetSandbox:
    """Calls the function from a query, in a read-only transaction."""

    name, differs, notes = "target", (), ()

    def __init__(self, db: oracledb.Connection, target: Target, harness: Harness):
        self.db, self.target = db, target
        db.call_timeout = CALL_LIMIT_MS

    def today(self) -> date:
        try:
            with self.db.cursor() as cursor:
                return cursor.execute("SELECT TRUNC(SYSDATE) FROM dual").fetchone()[0].date()
        finally:
            self.db.rollback()  # the next call must start a transaction of its own

    def run(self, env: dict, today: date) -> Outcome:
        """A timeout is tried once more."""
        for _ in range(2):
            start = time.perf_counter()
            try:
                outcome, day = self._attempt(env)
            except oracledb.Error as error:
                if getattr(error.args[0], "code", 0) in CHANGE_REFUSED:
                    raise SandboxFault("This function changes data. Vouch only runs functions that read") from error
                outcome, day = sort_error(error), today
            outcome.duration_ms = round((time.perf_counter() - start) * 1000)
            if outcome.kind != "timeout":
                break
        if outcome.kind == "env_error":
            raise SandboxFault(outcome.detail)
        if day != today:
            raise DayChanged
        return outcome

    def _attempt(self, env: dict) -> tuple[Outcome, date]:
        marks = ", ".join(f":{number}" for number in range(1, len(self.target.names) + 1))
        sql = f"SELECT {self.target.call}({marks}), TRUNC(SYSDATE) FROM dual"  # noqa: S608 (names from the dictionary)
        try:
            with self.db.cursor() as cursor:
                cursor.execute("SET TRANSACTION READ ONLY")
                cursor.setinputsizes(*(BINDS[KINDS[kind]] for kind in self.target.types))
                value, day = cursor.execute(sql, [env[name] for name in self.target.names]).fetchone()
            return Outcome("ok", {"result": tidy(value, self.target.returns == "character")}), day.date()
        finally:
            self.db.rollback()

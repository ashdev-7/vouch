"""One function in the user's own PostgreSQL database, described so that the engine in core/ can test it.

There is no setup file. The arguments come from the function's signature, and the rows are whatever the database
holds. We never change rows, so every table the function reads is named as something that was not tested.
"""

import re
from dataclasses import dataclass
from datetime import date, timedelta

import psycopg
from psycopg import errors

from core.harness import Harness
from core.judge import Outcome, SandboxFault
from core.sources import blank_comments
from core.values import tidy
from postgres.sandbox import TIME_LIMIT_MS, PostgresSandbox

DRIVER_ERROR = psycopg.Error
KINDS = {
    "smallint": "number", "integer": "number", "bigint": "number", "numeric": "number",
    "date": "date", "timestamp without time zone": "date", "timestamp with time zone": "date",
    "text": "text", "character varying": "text", "character": "text",
}  # fmt: skip
RETURNS = KINDS | {"boolean": "text"}  # seen as 'true' or 'false'
INTEGERS = {k: (-(2**b), 2**b - 1) for k, b in (("smallint", 15), ("integer", 31), ("bigint", 63))}
WHOLE = tuple(INTEGERS)
READABLE = ("sql", "plpgsql")
RIGHTS = """
SELECT array_remove(ARRAY[CASE WHEN rolsuper THEN 'superuser' END, CASE WHEN rolcreaterole THEN 'CREATEROLE' END,
  CASE WHEN rolcreatedb THEN 'CREATEDB' END, CASE WHEN rolreplication THEN 'REPLICATION' END], NULL)
  || ARRAY(SELECT rolname::text FROM pg_roles WHERE pg_has_role(current_user, oid, 'MEMBER') AND rolname IN
  ('pg_write_server_files', 'pg_execute_server_program', 'pg_write_all_data', 'pg_signal_backend')) AS rights
FROM pg_roles WHERE rolname = current_user
"""
# A read-only transaction does not stop these: files on the server, a second connection, old large objects, and locks.
CAN_SAVE = re.compile(
    r"\bcopy\b[^;]*\b(to|from)\b|\bdblink\w*|\blo_\w+|\blowrite\b"
    r"|\bpg_(try_)?advisory_lock\w*"
)
CLOCK = re.compile(
    r"\b(now|(transaction|statement|clock)_timestamp|current_(date|time|timestamp)|localtime(stamp)?|timeofday|getdate)\b"
    r"|\bage\s*\(|'\s*(now|today|tomorrow|yesterday)\s*'"  # age() with one argument counts from today
)
RESERVED = {"today", "date", "null", "true", "false", "and", "or", "not", "is", "in"}
FUNCTIONS = """
SELECT p.oid, p.oid::regprocedure::text AS name, p.prosrc, p.proargnames,
  ARRAY(SELECT format_type(t, NULL) FROM unnest(p.proargtypes::oid[]) WITH ORDINALITY AS a(t, n) ORDER BY n) AS types,
  format_type(p.prorettype, NULL) AS returns, p.proretset, p.prokind, l.lanname, quote_ident(n.nspname) || '.' ||
  quote_ident(p.proname) AS call, p.proname, l.lanpltrusted, pg_get_functiondef(p.oid) AS source
FROM pg_proc p JOIN pg_namespace n ON n.oid = p.pronamespace JOIN pg_language l ON l.oid = p.prolang
WHERE p.prokind = 'f' AND n.nspname NOT IN ('pg_catalog', 'information_schema')
  AND n.nspname NOT LIKE 'pg_toast%' ORDER BY 2
"""
TABLES = """
SELECT c.relname, c.relkind = 'f' AS far, c.oid::regclass::text AS name
FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace
WHERE c.relkind IN ('r', 'p', 'v', 'm', 'f') AND n.nspname NOT IN ('pg_catalog', 'information_schema')
"""


class NotPossible(Exception):
    """Vouch cannot do this here. The message is for the person or the agent who asked."""


def connect(url: str) -> psycopg.Connection:
    """Every transaction is read-only, and a user who could get around that is refused."""
    options = f"-c timezone=UTC -c statement_timeout={TIME_LIMIT_MS} -c default_transaction_read_only=on"
    db = psycopg.connect(url, connect_timeout=15, options=options, row_factory=psycopg.rows.dict_row)
    if rights := db.execute(RIGHTS).fetchone()["rights"]:
        db.close()
        raise NotPossible(f"This database user has too many rights: {', '.join(rights)}. Use one that may only read")
    db.rollback()
    return db


def is_alive(db: psycopg.Connection) -> bool:
    try:
        db.execute("SELECT 1")
        db.rollback()
        return True
    except psycopg.Error:
        return False


@dataclass
class Target:
    """What Vouch knows about one function."""

    name: str
    call: str
    source: str
    types: list[str]  # of the arguments, as PostgreSQL writes them
    names: list[str]  # of the arguments, as the rule language can write them
    returns: str
    problem: str | None  # why it cannot be tested
    reads: list[str]  # tables and views named in its code, or in functions that it calls
    gaps: list[str]
    reached: str = ""  # the code of this function and of everything that it calls


def functions(db: psycopg.Connection) -> dict[str, Target]:
    rows, tables = db.execute(FUNCTIONS).fetchall(), db.execute(TABLES).fetchall()
    db.rollback()
    return {row["name"]: describe(row, rows, tables) for row in rows if row["lanname"] in READABLE}


def describe(row: dict, rows: list[dict], tables: list[dict]) -> Target:
    code, called = body(row), [row]
    grown = True
    while grown:  # one level after another, until nothing new is called
        words = set(re.findall(r"\w+", code.lower()))
        new = [r for r in rows if r not in called and r["proname"].lower() in words]
        called += new
        code += "".join(f"\n{body(r)}" for r in new)
        grown = bool(new)
    texts, code = code, code.lower()
    reads = sorted(t["name"] for t in tables if re.search(rf"(?<!\w){re.escape(t['relname'].lower())}(?!\w)", code))
    others = sorted({r["proname"] for r in rows if r in called and r["lanname"] not in READABLE})
    gaps = [f"The code of {name} could not be read, so what it depends on is not known" for name in others]
    gaps += [f"The rows of {name} were not changed. Only what the database holds now was tested" for name in reads]
    if re.search(r"\bexecute\b", code):
        gaps.append("The code builds SQL while it runs, so what it reads cannot be listed")
    if re.search(r"\b(insert\s+into|update|delete\s+from|merge\s+into|truncate)\b", code):
        gaps.append("Some of this code changes data. That part was blocked, and its own error handling could hide it")
    if CLOCK.search(code):
        gaps.append("The code uses the current date or time. It was tested only today")
    if re.search(r"\b(current_setting|current_user|session_user)\b", code):
        gaps.append("The code reads a setting or the user name. Only one was tested")
    if any(kind.startswith("timestamp") for kind in row["types"]):
        gaps.append("Only midnight was tested. Dates here have no time of day")
    if any(KINDS.get(kind) == "text" for kind in row["types"]):
        gaps.append("An empty text ('') was not tested. PostgreSQL treats it as a value, and our rules cannot name it")
    unknown = [kind for kind in row["types"] if kind not in KINDS]
    problem = None
    if row["proretset"] or row["returns"] not in RETURNS:
        problem = f"It returns {'several rows' if row['proretset'] else row['returns']}, not one simple value"
    elif unknown:
        problem = f"Arguments of type {', '.join(unknown)} are not supported"
    elif not row["types"]:
        problem = "It has no arguments, so there is nothing to vary"
    unsafe = [r["proname"] for r in called if r["lanname"] not in ("c", "internal") and not r["lanpltrusted"]]
    if far := [t["name"] for t in tables if t["far"] and t["name"] in reads]:
        problem = f"It reads {far[0]} in another database, where our read-only transaction does not count"
    elif found := CAN_SAVE.search(code):
        problem = f"Its code uses {found.group().split()[0]}, which could save something outside this transaction"
    elif unsafe or ("execute" in code and any(r["proname"].startswith("dblink") for r in rows)):
        problem = "It runs code that we cannot check, and that could save something outside this transaction"
    names = argument_names(row["proargnames"] or [], len(row["types"]))
    return Target(
        row["name"], row["call"], row["source"], row["types"], names, row["returns"], problem, reads, gaps, texts
    )


def body(row: dict) -> str:
    """PostgreSQL keeps a standard SQL body (RETURN, BEGIN ATOMIC) only in the full definition."""
    return blank_comments(row["prosrc"] or row["source"])


def argument_names(given: list[str], count: int) -> list[str]:
    """Names that the rule language can read, and all different."""
    names = []
    for number in range(count):
        name = re.sub(r"\W", "_", (given[number] if number < len(given) else "").lower())
        if not re.fullmatch(r"[a-z][a-z0-9_]*", name) or name in RESERVED or name in names:
            name = f"argument{number + 1}"
        names.append(name)
    return names


def as_harness(target: Target, example: dict) -> Harness:
    """example: a normal call, chosen by the agent. Values around it are tried as well."""
    variables = {}
    for name, kind in zip(target.names, target.types, strict=True):
        value = example[name]
        low, high = INTEGERS.get(kind, (None, None))
        variables[name] = {
            "label": name.replace("_", " "), "type": KINDS[kind], "base": value, "nullable": True, "arg": name,
            "values": nearby(value, KINDS[kind], target.reached or target.source), "whole": kind in WHOLE,
            "low": low, "high": high, "why_limits": f"The type is {kind}" if high else "",
            "step": 1 if kind in WHOLE or KINDS[kind] != "number" else "0.01",
        }  # fmt: skip
    return Harness.model_validate({
        "unit": target.name, "description": "", "reset": "rollback", "tables": [], "rows": {},
        "variables": variables, "smoke": {"result": None},
        "call": {"function": target.call, "args": {name: f"${name}" for name in target.names}},
        "observe": {"result": {"label": "the result", "type": RETURNS[target.returns], "from": "return"}},
    })  # fmt: skip


def nearby(value, kind: str, source: str) -> list:
    if kind == "text":
        found = [text for text in re.findall(r"'([^'\n]{1,40})'", blank_comments(source)) if text.isprintable()]
        found = list(dict.fromkeys(found))[:20]  # codes are often compared in capitals, or with a space at the end
        written = [form for text in found for form in (text, text.lower(), text.upper(), f"{text} ")]
        return list(dict.fromkeys([*written, "a text that the code does not name"]))
    if kind == "number":
        return [0, 1, -1, *([value + 1, value - 1, value * 2, value * 10] if value is not None else [])]
    if value is None:
        return ["today"]
    near = [value + timedelta(days=days) for days in (-365, -30, -7, -1, 1, 7, 30, 365)]
    return [*near, value.replace(day=1), date(value.year, 12, 31), "today"]


class TargetSandbox(PostgresSandbox):
    """Runs the function in read-only transactions. Uses the arguments' exact types."""

    def __init__(self, db: psycopg.Connection, target: Target, harness: Harness):
        self.db, self.target, self.harness, self.differs = db, target, harness, []
        self.notes = []

    def today(self) -> date:
        try:
            return self.db.execute("SELECT current_date AS day").fetchone()["day"]
        finally:
            self.db.rollback()

    def run(self, env: dict, today: date) -> Outcome:
        """A rollback keeps the locks of a session, and SQL that is built while it runs can hide one from us."""
        try:
            return super().run(env, today)
        finally:
            if not self.db.closed:
                self.db.execute("SELECT pg_advisory_unlock_all()")
                self.db.rollback()

    def _attempt(self, env: dict) -> tuple[Outcome, date]:
        marks = ", ".join(f"%s::{kind}" for kind in self.target.types)  # types come from PostgreSQL's own list
        sql = f"SELECT {self.target.call}({marks}) AS result, current_date AS day"  # noqa: S608 (quoted by PostgreSQL)
        try:
            row = self.db.execute(sql, [env[name] for name in self.target.names]).fetchone()
        except errors.ReadOnlySqlTransaction as error:
            raise SandboxFault("This function changes data. Vouch only runs functions that read") from error
        value = row["result"]
        value = str(value).lower() if isinstance(value, bool) else tidy(value, self.target.returns == "character")
        return Outcome("ok", {"result": value}), row["day"]

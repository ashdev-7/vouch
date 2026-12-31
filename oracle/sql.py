"""Oracle statements whose table, column or user is only known while running.

A value travels beside a statement, but a name has to be written into it. Such a name is checked here first, and
refused if it could be anything else, whoever sent it.
"""

import re

from core.names import plain

QUOTED_PATH = re.compile(r'"[^"\0]{1,128}"(\."[^"\0]{1,128}"){1,2}')
KINDS = ("VIEW", "FUNCTION", "PROCEDURE", "TABLE")
PASSWORD = re.compile(r"[A-Za-z0-9_#]{12,60}")


def quoted(name: str) -> str:
    """For names that exist already in the user's database, which may hold spaces or small letters. Never a quote."""
    if not 0 < len(name) <= 128 or '"' in name or "\0" in name:
        raise ValueError(f"not an Oracle name: {name!r}")
    return f'"{name}"'


def make_copy(table: str) -> str:
    return f"CREATE TABLE {plain('PB_' + table)} AS SELECT * FROM {plain(table)}"  # noqa: S608


def drop(kind: str, name: str) -> str:
    if kind not in KINDS:
        raise ValueError(f"cannot drop a {kind}")
    return f"DROP {kind} {quoted(name)}{' CASCADE CONSTRAINTS PURGE' if kind == 'TABLE' else ''}"


def call_today(function: str, arguments: int) -> str:
    """Call a function inside a query, and read the day with it. function: quoted owner, package if any, and name."""
    if not QUOTED_PATH.fullmatch(function):
        raise ValueError(f"not a quoted Oracle function: {function!r}")
    marks = ", ".join(f":{number}" for number in range(1, arguments + 1))
    return f"SELECT {function}({marks}), TRUNC(SYSDATE) FROM dual"  # noqa: S608


def set_user(name: str, password: str, exists: bool) -> str:
    if not PASSWORD.fullmatch(password):
        raise ValueError(f"password for {name} must be 12 to 60 letters, digits, _ or #")
    return f'{"ALTER" if exists else "CREATE"} USER {plain(name)} IDENTIFIED BY "{password}"'


def allow(rights: tuple[str, ...], name: str) -> str:
    if not all(re.fullmatch(r"[A-Z]+( [A-Z]+)*", right) for right in rights):
        raise ValueError(f"not a list of rights: {rights}")
    return f"GRANT {', '.join(rights)} TO {plain(name)}"


def give_space(name: str, tablespace: str) -> str:
    return f"ALTER USER {plain(name)} QUOTA 200M ON {plain(tablespace)}"


def use_schema(name: str) -> str:
    return f"ALTER SESSION SET CURRENT_SCHEMA = {plain(name)}"

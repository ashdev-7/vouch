"""A unit may only be used if all of these checks pass (PRD 7.6)."""

from collections.abc import Callable

from core.harness import Harness, base_case, everything_called, resolve
from core.judge import SandboxFault
from core.rows import object_sql
from core.sources import COMMITTING, blank_comments
from oracle.pool import SCHEMA, OraclePool


def commits(name: str) -> bool:
    """Whether the unit or anything it calls controls its own transaction."""
    code = [blank_comments(object_sql(path), strings=True) for path in everything_called(name)]
    return any(COMMITTING.search(text) for text in code)


def preflight(harness: Harness, open_sandbox: Callable, is_valid: Callable[[str], bool]) -> str | None:
    """None if the unit is usable, otherwise the reason. open_sandbox(harness) gives a Sandbox."""
    if commits(harness.unit) and harness.reset != "restore":
        return "The code commits, but its harness says rollback"
    if not is_valid(harness.unit):
        return "The code does not compile in the test database"
    sandbox = None
    try:
        sandbox = open_sandbox(harness)
        sandbox.verify()
        today = sandbox.today()
        outcomes = [sandbox.run(base_case(harness, today), today) for _ in range(3)]
        sandbox.verify()
    except SandboxFault as error:
        return f"The test database reported a problem: {error}"
    finally:
        if sandbox:
            sandbox.close()
    smoke = {name: resolve(value, today) for name, value in harness.smoke.items()}
    if outcomes[0].kind != "ok" or outcomes[0].values != smoke:
        return f"The normal case gave {_short(outcomes[0])} instead of {_short_values(smoke)}"
    if not all(o.same_as(outcomes[0]) for o in outcomes):
        return "Three identical calls gave different results"
    return None


def valid_in(pool: OraclePool) -> Callable[[str], bool]:
    """Oracle marks a unit invalid if anything it calls is invalid."""

    def is_valid(name: str) -> bool:
        with pool.cursor() as cursor:
            cursor.execute(
                "SELECT status FROM all_objects WHERE owner = :1 AND object_name = :2 "
                "AND object_type IN ('FUNCTION', 'PROCEDURE')",
                [SCHEMA, name.upper()],
            )
            row = cursor.fetchone()
            return row is not None and row[0] == "VALID"

    return is_valid


def _short(outcome) -> str:
    return _short_values(outcome.values) if outcome.kind == "ok" else outcome.detail or outcome.kind


def _short_values(values: dict) -> str:
    return ", ".join(f"{name} = {'empty' if v is None else v}" for name, v in values.items())

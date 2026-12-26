"""PostgreSQL access: a small pool and plain SQL."""

import json
from contextlib import contextmanager
from typing import Any

from psycopg import Connection
from psycopg.rows import dict_row
from psycopg.types.json import set_json_dumps
from psycopg_pool import ConnectionPool

set_json_dumps(lambda value: json.dumps(value, default=str))


class Database:
    def __init__(self, url: str):
        self.pool = ConnectionPool(
            url, min_size=1, max_size=10, timeout=10, open=False, kwargs={"row_factory": dict_row}
        )

    def open(self) -> None:
        self.pool.open()

    def close(self) -> None:
        self.pool.close()

    @contextmanager
    def tx(self):
        """One transaction. Commits at the end, rolls back on any error."""
        with self.pool.connection() as connection:
            yield connection

    def all(self, sql: str, params: Any = ()) -> list[dict]:
        with self.tx() as tx:
            return tx.execute(sql, params).fetchall()

    def one(self, sql: str, params: Any = ()) -> dict | None:
        with self.tx() as tx:
            return tx.execute(sql, params).fetchone()

    def run(self, sql: str, params: Any = ()) -> int:
        with self.tx() as tx:
            return tx.execute(sql, params).rowcount


def audit(tx: Connection | Database, actor: str, action: str, run_id=None, **detail) -> None:
    """Works inside a transaction or on its own. Details never hold passwords, prompts or code."""
    sql = "INSERT INTO audit_event (run_id, actor, action, detail) VALUES (%s, %s, %s, %s)"
    values = (run_id, actor, action, json.dumps(detail, default=str))
    (tx.run if isinstance(tx, Database) else tx.execute)(sql, values)

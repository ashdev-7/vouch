"""One lock per code unit, kept in PostgreSQL so that every copy of Vouch respects it."""

import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager

from app.db import Database
from core.harness import harnesses

SPACE, WAIT_SECONDS = 727002, 0.2  # the first number keeps these apart from the lock in scripts/migrate.py


class UnitLocks:
    def __init__(self, db: Database):
        self.db = db
        self.names = {name: name for name in harnesses()}
        # A unit that commits changes its tables for everybody, so units that share them take turns.
        committing = [h for h in harnesses().values() if h.reset == "restore"]
        shared = {t for h in committing for t in h.tables}
        self.names |= {n: "committing units" for n, h in harnesses().items() if shared & set(h.tables)}

    @contextmanager
    def hold(self, unit: str, check_stop: Callable[[], None] = lambda: None) -> Iterator[None]:
        """PostgreSQL frees the lock by itself if this process dies. check_stop may raise to end the wait."""
        key = [SPACE, self.names[unit]]
        with self.db.pool.connection() as connection:
            connection.autocommit = True  # no transaction stays open while the unit is tested
            try:
                while not _ask(connection, "SELECT pg_try_advisory_lock(%s, hashtext(%s)) AS yes", key):
                    check_stop()
                    time.sleep(WAIT_SECONDS)
                try:
                    yield
                finally:
                    _ask(connection, "SELECT pg_advisory_unlock(%s, hashtext(%s)) AS yes", key)
            finally:
                if not connection.closed:
                    connection.autocommit = False


def _ask(connection, sql: str, params: list) -> bool:
    return connection.execute(sql, params).fetchone()["yes"]

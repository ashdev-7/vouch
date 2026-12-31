"""Oracle connections for the low-rights user (PRD 12.6)."""

import threading
from contextlib import contextmanager

import oracledb

from oracle.sql import use_schema

CALL_TIMEOUT_MS = 5000
SCHEMA = "VOUCH_OWNER"


class OraclePool:
    SIZE = 4

    def __init__(self, user: str, password: str, dsn: str):
        self._settings = {"user": user, "password": password, "dsn": dsn}
        self._pool: oracledb.ConnectionPool | None = None
        self._lock = threading.Lock()

    def _open(self) -> oracledb.ConnectionPool:
        """Opened on first use, so that the web app starts even while the database is asleep."""
        with self._lock:
            if self._pool is None:
                self._pool = oracledb.create_pool(
                    **self._settings, min=0, max=self.SIZE, increment=1, tcp_connect_timeout=15,
                    getmode=oracledb.POOL_GETMODE_TIMEDWAIT, wait_timeout=20_000, session_callback=_prepare,
                )  # fmt: skip
            return self._pool

    def acquire(self) -> oracledb.Connection:
        return self._open().acquire()

    def drop(self, connection: oracledb.Connection) -> None:
        """After a timeout the session may still be busy, so it never goes back to the pool."""
        self._open().drop(connection)

    @contextmanager
    def cursor(self):
        with self.acquire() as connection, connection.cursor() as cursor:
            yield cursor

    def is_awake(self) -> bool:
        try:
            with self.cursor() as cursor:
                cursor.execute("SELECT 1 FROM dual")
                return cursor.fetchone() is not None
        except oracledb.Error:
            return False


def _prepare(connection: oracledb.Connection, _tag) -> None:
    connection.call_timeout = CALL_TIMEOUT_MS
    with connection.cursor() as cursor:
        cursor.execute(use_schema(SCHEMA))

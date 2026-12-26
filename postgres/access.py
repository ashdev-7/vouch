"""What the app needs from the test database, on PostgreSQL. oracle/access.py offers the same on Oracle."""

import logging
import threading

import psycopg

from core.harness import Harness
from postgres.build import FILES, build
from postgres.sandbox import PostgresSandbox

log = logging.getLogger("vouch.postgres")


class PostgresAccess:
    label = "ADempiere's PostgreSQL version"
    warning = "Tests here run ADempiere's PostgreSQL version of each function, not the Oracle version shown"

    def __init__(self, url: str):
        """url: an empty database that Vouch may wipe, with a user that may create roles."""
        self.owner_url, self.url = url, ""
        self.building = threading.Lock()

    def is_awake(self) -> bool:
        """The first caller builds the test data. Others are told to wait meanwhile."""
        if self.url:
            return self._answers()
        if not self.building.acquire(blocking=False):
            return False
        try:
            self.url = self.url or build(self.owner_url)
            return True
        except psycopg.OperationalError:
            log.warning("the test database does not answer yet")
            return False
        finally:
            self.building.release()

    def _answers(self) -> bool:
        try:
            with psycopg.connect(self.url, connect_timeout=5) as db:
                return db.execute("SELECT 1").fetchone() is not None
        except psycopg.OperationalError:
            return False

    def missing(self, name: str) -> str | None:
        """Why this unit cannot be tested here, or None."""
        return None if name in FILES else "ADempiere has no PostgreSQL version of it. It is tested on Oracle only"

    def is_valid(self, name: str) -> bool:
        """PostgreSQL refuses a broken function when it is created or first called, and preflight calls each one."""
        return name in FILES

    def open(self, harness: Harness) -> PostgresSandbox:
        return PostgresSandbox(self.url, harness)

"""What the app needs from the test database. postgres/access.py offers the same without Oracle."""

from core.harness import Harness
from oracle.pool import OraclePool
from oracle.preflight import valid_in
from oracle.sandbox import Sandbox


class OracleAccess:
    label = "Oracle"
    warning = ""  # shown on every page when the results are not from a live Oracle

    def __init__(self, user: str, password: str, dsn: str):
        self.pool = OraclePool(user, password, dsn)
        self.is_valid = valid_in(self.pool)
        self.is_awake = self.pool.is_awake

    def missing(self, _name: str) -> None:
        """Every unit has an Oracle version."""

    def open(self, harness: Harness) -> Sandbox:
        return Sandbox(self.pool, harness)


class NoDatabase:
    """Replay mode: saved results can be read and reviewed, but nothing new can be tested."""

    label = "no database"

    def __init__(self, recorded_on: str = ""):
        results = f"results recorded on {recorded_on}" if recorded_on else "there are no recorded results yet"
        self.warning = f"Replay mode: {results}. Nothing new can be tested here"

    def is_awake(self) -> bool:
        return False

    def missing(self, _name: str) -> str:
        return self.warning

    def is_valid(self, _name: str) -> bool:
        return False

    def open(self, _harness: Harness):
        raise RuntimeError("replay mode has no test database")

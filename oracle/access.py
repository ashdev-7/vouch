"""What the app needs from the test database. evals/postgres_trial.py offers the same for development."""

from core.harness import Harness
from oracle.pool import OraclePool
from oracle.preflight import valid_in
from oracle.sandbox import Sandbox


class OracleAccess:
    warning = ""  # shown on every page when the results are not from a live Oracle

    def __init__(self, user: str, password: str, dsn: str):
        self.pool = OraclePool(user, password, dsn)
        self.is_valid = valid_in(self.pool)
        self.is_awake = self.pool.is_awake

    def open(self, harness: Harness) -> Sandbox:
        return Sandbox(self.pool, harness)


class NoOracle:
    """Replay mode: saved results can be read and reviewed, but nothing new can be tested."""

    warning = "Replay mode: there is no test database here, so only recorded results are shown"

    def is_awake(self) -> bool:
        return False

    def is_valid(self, _name: str) -> bool:
        return False

    def open(self, _harness: Harness):
        raise RuntimeError("replay mode has no test database")

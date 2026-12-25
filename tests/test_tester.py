"""The eval tester shares a small pool of database connections."""

from datetime import date

from core.harness import harnesses
from evals.tester import OPEN_AT_ONCE, Tester
from oracle.pool import OraclePool


class Counted:
    open_now = most = 0

    def __init__(self, _harness):
        Counted.open_now += 1
        Counted.most = max(Counted.most, Counted.open_now)

    def today(self):
        return date(2026, 1, 1)

    def close(self):
        Counted.open_now -= 1


def test_every_unit_can_be_used_without_running_out_of_connections():
    tester = Tester(Counted, lambda _: True, "oracle")
    for unit in harnesses():
        first, _ = tester.sandbox(unit)
        assert tester.sandbox(unit)[0] is first
    assert Counted.most == OPEN_AT_ONCE < OraclePool.SIZE

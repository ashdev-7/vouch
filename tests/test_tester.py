"""The eval tester shares a small pool of database connections."""

from datetime import date

from core.harness import harnesses
from core.judge import DayChanged, Outcome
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


def test_a_score_is_as_careful_as_the_app_where_postgres_differs(trial):
    """31 December: the score called a rule supported that is wrong on Oracle, and the app had held it back."""
    tester = Tester(trial.open, trial.is_valid, "postgres")
    when = "term_id == 9901 and doc_date is not null and due_fixed == 'Y' and month_offset is null and fix_day is null"
    found = tester.report({"unit": "paymentTermDueDays", "when": when, "target": "result", "expect": "0"})
    assert (found["status"], found["verdict"]) == ("held", "INSUFFICIENT_EVIDENCE")
    assert "the Oracle code can stop" in found["not_tested"][0]


def test_a_rule_starts_again_when_midnight_passes():
    """31 December: the engine trial on Oracle stopped at 00:00 UTC, and CI failed."""
    days = [date(2026, 12, 30), date(2026, 12, 31)]

    class Midnight:
        def __init__(self, _harness):
            self.day = days.pop(0)

        def today(self):
            return self.day

        def run(self, _env, today):
            if today == date(2026, 12, 30):
                raise DayChanged
            return Outcome("ok", {"result": None})

        def close(self):
            pass

    tester = Tester(Midnight, lambda _: True, "oracle")
    rule = {"unit": "currencyRound", "when": "amount is null", "target": "result", "expect": "null"}
    assert tester.test(rule).status == "held" and tester.sandbox("currencyRound")[1] == date(2026, 12, 31)

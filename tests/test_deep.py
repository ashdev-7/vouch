"""The second round: more mixtures, every day of the calendar, a time of day, and rules that say "no effect"."""

from datetime import date, datetime
from decimal import Decimal

import pytest

from core.blind import gaps_of
from core.deep import calendar, missing_days
from core.gaps import find_gaps
from core.harness import harnesses
from core.judge import Outcome, attack, parse_rule
from core.language import CannotTest, evaluate, parse
from core.limits import DATE_PARTS
from core.render import sentence
from tests.test_judge import DATES, HARNESS, TODAY, make_harness, program, test_rule


def result(value) -> Outcome:
    return Outcome("ok", {"result": Decimal(value)})


def test_a_single_odd_day_is_found():
    """Wrong on one day of a leap year only. No fixed list of dates would hold it."""

    def odd(env, _fresh=False):
        return result(1 if env["paid"] == date(2028, 7, 19) else 0)

    verdict = test_rule("paid is not null", "0", odd)
    assert verdict.status == "broken" and verdict.tries > 300
    assert verdict.checks[-1].env["paid"] == date(2028, 7, 19)


def test_a_day_that_matters_only_with_a_flag_is_found():
    def odd(env, _fresh=False):
        return result(env["paid"] is not None and env["paid"].weekday() == 6 and env["flag"] == "Y")

    assert test_rule("paid is not null", "0", odd).status == "broken"


def test_the_calendar_holds_every_kind_of_day():
    days = calendar(HARNESS, "paid", TODAY)
    assert {d.weekday() for d in days} == set(range(7)) and {d.day for d in days} == set(range(1, 32))
    assert date(2028, 2, 29) in days and len({(d.month, d.day) for d in days}) == 366


def test_the_second_round_is_counted_but_only_a_break_is_kept():
    verdict = test_rule("paid is null", "5")
    assert verdict.status == "held" and verdict.applicable == len(verdict.checks) + len(verdict.more)
    kept = []

    def run(env, fresh=False):
        kept.append(fresh)
        return program(env)

    dated = test_rule("paid is not null and amount >= 50", "amount", run)
    assert dated.more and kept.count(True) >= len(dated.more)
    assert missing_days(HARNESS, parse("paid is not null", {"paid"}), TODAY, dated.matching()) == []


def test_a_day_that_was_not_tried_is_still_named():
    """The gap closes because of the tests that ran, and not because a sweep exists."""
    when, few = parse("paid is not null", {"paid"}), [{"amount": Decimal(1), "paid": TODAY, "flag": "N"}]
    assert missing_days(HARNESS, when, TODAY, few) == ["payment date"]


def test_a_time_of_day_that_changes_the_answer_is_reported():
    def exact(env, _fresh=False):
        return result(isinstance(env["paid"], datetime))

    assert "13:30:00" in test_rule("paid is not null", "0", exact).clock or "00:00:01" in test_rule(
        "paid is not null", "0", exact
    ).clock  # fmt: skip
    assert test_rule("paid is not null", "0", lambda env, _fresh=False: result(0)).clock == ""
    assert test_rule("paid is null", "5").clock is None  # there is no date to give an hour


def test_no_effect_holds_and_breaks():
    assert test_rule("true", "unaffected_by(flag)").status == "held"
    broken = test_rule("paid is not null", "unaffected_by(amount)")
    assert broken.status == "broken"
    failing = next(check for check in broken.checks if check.minimal)
    assert failing.expected != failing.outcome.values["result"]


def test_no_effect_looks_at_errors_too():
    def fails(env, _fresh=False):
        return Outcome("app_error", error=20100) if env["flag"] == "Y" else result(0)

    assert test_rule("true", "unaffected_by(flag)", fails).status == "broken"
    assert test_rule("true", "unaffected_by(flag)", fails, target="error").status == "broken"


@pytest.mark.parametrize(
    ("when", "expect"),
    [
        ("flag == 'Y'", "unaffected_by(flag)"),  # it cannot be changed alone
        ("true", "unaffected_by(amount + 1)"),
        ("true", "unaffected_by(today)"),
        ("true", "1 + unaffected_by(flag)"),
        ("unaffected_by(flag)", "1"),
    ],
)
def test_no_effect_is_refused_where_it_means_nothing(when, expect):
    with pytest.raises(CannotTest):
        parse_rule({"when": when, "expect": expect, "target": "result"}, HARNESS)
    with pytest.raises(CannotTest):
        evaluate(parse("unaffected_by(flag)", {"flag"}), {"flag": "Y"})


def test_no_effect_in_words_and_as_a_gap():
    rule = parse_rule({"when": "amount > 5", "expect": "unaffected_by(flag)", "target": "result"}, HARNESS)
    assert sentence(rule, HARNESS) == "When amount is more than 5, flag changes nothing: the result stays the same."
    attempts = [({"amount": Decimal(10), "paid": TODAY, "flag": "N"}, result(0), ())]
    assert find_gaps(attempts, [rule], TODAY, HARNESS)  # it does not say what the result is, so it explains nothing


@pytest.mark.source
def test_the_gap_about_dates_closes_only_after_every_day():
    harness = harnesses()["paymentTermDueDate"]
    rule = parse_rule({"when": "true", "expect": "null", "target": "result"}, harness)
    nothing = lambda env, _fresh: Outcome("ok", {"result": None})  # noqa: E731
    source = "IF TO_CHAR(DocDate, 'D') = 1 THEN x := ADD_MONTHS(DocDate, 1); END IF;"
    full = attack(rule, harness, source, date(2026, 12, 31), nothing)
    assert DATE_PARTS not in gaps_of(rule, harness, full, date(2026, 12, 31))
    full.more = []
    assert DATE_PARTS in gaps_of(rule, harness, full, date(2026, 12, 31))


def test_no_effect_compares_with_the_same_other_value_every_time():
    """Only one other amount gives another result. A confirmation with a different one would call this unstable."""

    def rare(env, _fresh=False):
        return result(env["amount"] == 70 and env["flag"] == "Y")

    verdict = test_rule("true", "unaffected_by(amount)", rare)
    assert verdict.status == "broken"


def test_no_effect_needs_a_second_value():
    stuck = make_harness(
        variables={"flag": {"label": "flag", "type": "text", "base": "N", "values": ["N"], "arg": "C"}},
        call={"function": "demo", "args": {"C": "$flag"}},
    )
    rule = parse_rule({"when": "true", "expect": "unaffected_by(flag)", "target": "result"}, stuck)
    assert attack(rule, stuck, "", TODAY, lambda env, _fresh: result(1)).status == "weak"


def test_a_second_round_that_ran_out_of_time_says_so(monkeypatch):
    monkeypatch.setattr("core.judge.SECONDS", -1)
    verdict = test_rule("paid is not null", "0", lambda env, _fresh=False: result(0))
    assert verdict.cut and verdict.more == [] and verdict.tries <= 301


def test_a_time_that_the_program_cuts_off_is_reported_unless_the_rule_cuts_it_too():
    """The developer labelled this kind of rule wrong (R022), and the engine had called it supported."""

    def cuts(env, _fresh=False):
        value = env["paid"]
        return Outcome("ok", {"due": value.date() if isinstance(value, datetime) else value})

    def clock(expect: str) -> str:
        rule = parse_rule({"when": "paid is not null", "expect": expect, "target": "due"}, DATES)
        return attack(rule, DATES, "", TODAY, cuts).clock

    assert "read exactly, the rule says" in clock("paid")
    assert clock("trunc_date(paid)") == ""

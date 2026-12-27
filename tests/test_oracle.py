"""Against a real Oracle sandbox. Runs in CI after scripts/build_sandbox.py (PRD 24)."""

import os
from datetime import date
from types import SimpleNamespace

import oracledb
import pytest
from fastapi.testclient import TestClient

from core.confidence import INSUFFICIENT, SUPPORTED
from core.harness import base_case, harnesses
from core.judge import SandboxFault
from evals.compare_databases import compare
from evals.engine_trial import TRUE_RULES
from evals.tester import Tester
from oracle.access import OracleAccess
from oracle.preflight import preflight
from oracle.sandbox import ResetMismatch, Sandbox, sort_error
from postgres.build import FILES
from postgres.sandbox import DIFFERS
from scripts.migrate import migrate
from tests.conftest import SAVED
from tests.fake_site import Site
from tests.test_app import decide, rules, start
from tests.test_false_confidence import AUDIT, report_on

needs_oracle = pytest.mark.skipif(not os.environ.get("ORACLE_DSN"), reason="needs ORACLE_DSN")


class Info:
    def __init__(self, code, full_code="", text=""):
        self.code, self.full_code = code, full_code or f"ORA-{code:05}"
        self.text = text or self.full_code

    def __str__(self):
        return self.text


@pytest.mark.parametrize(
    ("code", "full", "kind"),
    [(20100, "", "app_error"), (1403, "", "app_error"), (6502, "", "app_error"), (942, "", "env_error"),
     (4068, "", "env_error"), (6550, "", "env_error"), (99999, "", "env_error"), (0, "DPY-4024", "timeout"),
     (0, "DPY-4011", "env_error"), (1013, "", "timeout")],
)  # fmt: skip
def test_error_sorting(code, full, kind):
    assert sort_error(oracledb.DatabaseError(Info(code, full))).kind == kind


def test_a_connection_lost_while_stopping_a_slow_call_is_a_timeout():
    text = "DPY-4011: closed\nsocket timed out while recovering from previous socket timeout"
    assert sort_error(oracledb.DatabaseError(Info(0, "DPY-4011", text))).kind == "timeout"


def test_closing_a_lost_connection_does_not_fail():
    def lost():
        raise oracledb.InterfaceError(Info(0, "DPY-1001"))

    dropped, sandbox = [], object.__new__(Sandbox)
    sandbox.connection = SimpleNamespace(rollback=lost)
    sandbox.pool = SimpleNamespace(drop=dropped.append)
    sandbox.close()
    assert dropped == [sandbox.connection]


@pytest.fixture(scope="module")
def access():
    return OracleAccess("VOUCH_RUN", os.environ["ORACLE_PASSWORD"], os.environ["ORACLE_DSN"])


@pytest.fixture
def open_sandbox(access):
    opened = []

    def opener(name):
        opened.append(access.open(harnesses()[name]))
        return opened[-1]

    yield opener
    for sandbox in opened:
        sandbox.close()


@needs_oracle
@pytest.mark.parametrize("name", list(harnesses()))
def test_preflight(access, name):
    assert preflight(harnesses()[name], access.open, access.is_valid) is None


@needs_oracle
@pytest.mark.parametrize("name", ["invoiceDiscount", "nextidfunc"])
def test_both_reset_modes_leave_no_trace(open_sandbox, name):
    sandbox = open_sandbox(name)
    today = sandbox.today()
    first = sandbox.run(base_case(harnesses()[name], today), today)
    assert sandbox.checksum() == sandbox.base
    assert first.same_as(sandbox.run(base_case(harnesses()[name], today), today))


@needs_oracle
def test_a_changed_table_stops_the_unit(open_sandbox):
    sandbox = open_sandbox("acctBalance")
    with sandbox.connection.cursor() as cursor:
        cursor.execute("UPDATE C_ELEMENTVALUE SET NAME = 'changed'")
    with pytest.raises(ResetMismatch):
        sandbox.verify()


@needs_oracle
def test_a_slow_call_times_out_and_the_next_one_works(open_sandbox):
    """Another session holds a row lock, so the set-up has to wait until the time limit."""
    blocker, sandbox = open_sandbox("acctBalance"), open_sandbox("acctBalance")
    with blocker.connection.cursor() as cursor:
        cursor.execute("UPDATE C_ELEMENTVALUE SET ACCOUNTSIGN = 'N'")
    today = sandbox.today()
    env = base_case(harnesses()["acctBalance"], today)
    assert sandbox.run(env, today).kind == "timeout"
    blocker.connection.rollback()
    assert sandbox.run(env, today).kind == "ok"


@needs_oracle
def test_a_missing_row_is_our_fault(open_sandbox):
    sandbox = open_sandbox("acctBalance")
    with sandbox.connection.cursor() as cursor:
        cursor.execute("DELETE FROM C_ELEMENTVALUE")
    with pytest.raises(SandboxFault):
        sandbox.run(base_case(harnesses()["acctBalance"], date(2026, 1, 1)), sandbox.today())


@needs_oracle
def test_an_oracle_result_is_marked_oracle_verified(access, empty_database):
    """The same path as on the site, with the real Oracle code behind it."""
    migrate(empty_database)
    site = Site(empty_database, access, SAVED["extract"], SAVED["repair"])
    with TestClient(site.app):
        address = start(site, site.browser("engineer")).headers["location"]
        site.worker.step()
        rule = next(r for r in rules(site).values() if r["status"] == "held")
        assert rule["database"] == "oracle"
        decide(site.browser("approver"), rule, checked="yes")
        site.browser("approver").post(f"{address}/publish")
        [text] = [t for name, t in site.hub.files.items() if name.startswith("rules/")]
        assert "oracle_verified: true" in text and "not checked on Oracle" not in text
        assert "tested against the original Oracle program" in site.hub.pulls[0]["body"]


@pytest.fixture(scope="module")
def tester(access):
    made = Tester(access.open, access.is_valid, "oracle")
    yield made
    for sandbox, _ in made.sandboxes.values():
        sandbox.close()


@needs_oracle
@pytest.mark.parametrize("name", AUDIT)
def test_a_wrong_rule_is_never_supported_on_oracle(tester, name):
    unit, when, expect, allowed = AUDIT[name]
    assert report_on(tester, unit, when, expect)["verdict"] in allowed


@needs_oracle
@pytest.mark.parametrize("number", range(len(TRUE_RULES)))
def test_true_rules_survive_on_oracle(tester, number):
    assert report_on(tester, *TRUE_RULES[number])["verdict"] in (SUPPORTED, INSUFFICIENT)


@needs_oracle
@pytest.mark.parametrize("name", sorted(set(FILES) & set(harnesses())))
def test_every_difference_is_declared(tester, trial, name):
    """Month ends, negative numbers, empty values and three decimals too, not only the values of the harness file."""
    found = compare(harnesses()[name], tester, Tester(trial.open, trial.is_valid, "postgres"), 40)
    assert not found["different"] or name in DIFFERS, found["examples"][:1]

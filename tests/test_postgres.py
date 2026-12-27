"""The PostgreSQL test database: few rights, nothing left behind, and honest about what it is not."""

from datetime import date
from decimal import Decimal

import psycopg
import pytest

from core.harness import base_case, harnesses
from core.judge import NO_NUMBER, CannotTest, DayChanged, Outcome, SandboxFault, agrees
from oracle.preflight import preflight
from postgres.access import PostgresAccess
from postgres.build import FILES, build
from postgres.sandbox import calls

MUST_FAIL = (
    "CREATE TABLE x1 (a int)", "DROP TABLE c_currency", "DELETE FROM c_currency",
    "INSERT INTO c_currency DEFAULT VALUES",
    "CREATE ROLE x1", "SELECT pg_read_file('/etc/passwd')", "COPY c_currency TO PROGRAM 'true'",
)  # fmt: skip


@pytest.mark.parametrize("name", [n for n in harnesses() if n in FILES])
def test_every_unit_with_a_postgres_version_can_be_used(trial, name):
    assert preflight(harnesses()[name], trial.open, trial.is_valid) is None


def test_the_one_unit_without_a_postgres_version_says_so(trial):
    missing = {name: trial.missing(name) for name in harnesses() if trial.missing(name)}
    assert list(missing) == ["AD_Sequence_Doc"] and "tested on Oracle only" in missing["AD_Sequence_Doc"]


@pytest.mark.parametrize("statement", MUST_FAIL)
def test_the_code_runs_without_the_right_to_do_harm(trial, statement):
    with psycopg.connect(trial.url) as db, pytest.raises(psycopg.errors.InsufficientPrivilege):
        db.execute(statement)


def test_a_unit_that_changes_a_table_leaves_nothing_behind(trial):
    def rows():
        with psycopg.connect(trial.url) as db:
            return db.execute("SELECT * FROM ad_sequence ORDER BY 1").fetchall()

    before, harness = rows(), harnesses()["nextidfunc"]
    sandbox = trial.open(harness)
    try:
        today = sandbox.today()
        assert sandbox.run(base_case(harness, today), today).kind == "ok"
        assert rows() == before
        with pytest.raises(DayChanged):
            sandbox.run(base_case(harness, today), date(2020, 1, 1))
    finally:
        sandbox.close()


def test_an_oracle_error_number_is_never_guessed():
    harness, stopped = harnesses()["invoiceDiscount"], Outcome("app_error", error=NO_NUMBER)
    assert not agrees(None, stopped, "error", harness)
    with pytest.raises(CannotTest):
        agrees(20100, stopped, "error", harness)


def test_a_database_that_is_down_is_our_fault_and_not_a_broken_rule():
    down = PostgresAccess("postgresql://nobody@127.0.0.1:1/none")
    assert not down.is_awake()
    down.url = down.owner_url
    assert not down.is_awake()
    with pytest.raises(SandboxFault):
        down.open(harnesses()["invoiceDiscount"])


def test_the_comparison_of_the_databases_sees_a_difference():
    from evals.compare_databases import same

    harness, D = harnesses()["invoiceDiscount"], Decimal
    ten = Outcome("ok", {"result": D("10.00")})
    assert same(ten, Outcome("ok", {"result": D(10)}), harness)
    assert not same(ten, Outcome("ok", {"result": D("10.01")}), harness)
    assert not same(ten, Outcome("ok", {"result": None}), harness)
    assert not same(ten, Outcome("app_error", error=NO_NUMBER), harness)
    assert same(Outcome("app_error", error=1476), Outcome("app_error", error=NO_NUMBER), harness)


def test_units_that_use_add_months_declare_it(trial):
    """Vouch replaces this function of the port, so the approver has to know that it is not ADempiere's code."""
    using = {name for name in harnesses() if name in FILES and calls(name, "add_months")}
    assert using == {"paymentTermDueDate", "paymentTermDueDays", "invoiceOpen"}  # the last one through a view
    for name in using:
        assert any("ADD_MONTHS" in note for note in trial.open(harnesses()[name]).notes), name


def test_units_that_ask_for_today_declare_whose_day_it_is(trial):
    using = {name for name in harnesses() if name in FILES and calls(name, "sysdate")}
    assert "invoiceDiscount" in using
    for name in using:
        assert any("UTC" in note for note in trial.open(harnesses()[name]).notes), name


def test_a_foreign_database_is_not_wiped(empty_database):
    """The second audit, SEC-5: one wrong address was enough to lose somebody's tables."""
    with psycopg.connect(empty_database) as owner:
        owner.execute("CREATE TABLE customers (id int)")
    with pytest.raises(ValueError, match="1 table"):
        build(empty_database)
    with psycopg.connect(empty_database) as owner:
        assert owner.execute("SELECT to_regclass('public.customers')").fetchone()[0]
        owner.execute("DROP TABLE customers")
    build(empty_database)
    build(empty_database)  # its own database may be built again

"""Any function of an Oracle database. These tests need no Oracle: they describe rows of its data dictionary.

The same path against a real Oracle is in test_oracle.py and runs in CI."""

import re
from datetime import date, datetime
from decimal import Decimal

import pytest

from connector.oracle_target import ARGUMENTS, DEPENDENCIES, SOURCES, Dictionary, TargetSandbox, address, describe
from connector.target import as_harness

FEE = "FUNCTION late_fee(p_days NUMBER) RETURN NUMBER IS\nBEGIN\n  RETURN LEAST(p_days, 45);\nEND;"


def argument(position, kind, name=None, function="LATE_FEE", package=None, overload=None, in_out="IN"):
    return {"owner": "SHOP", "package_name": package, "object_name": function, "overload": overload,
            "position": position, "argument_name": name, "data_type": kind, "in_out": in_out}  # fmt: skip


def described(source=FEE, uses=(), more_sources=None, arguments=None):
    """uses: (type, owner, name, link) of each thing that the function refers to."""
    rows = arguments or [argument(0, "NUMBER", in_out="OUT"), argument(1, "NUMBER", "P_DAYS")]
    depends = {("SHOP", "LATE_FEE"): [("PACKAGE", "SYS", "STANDARD", None), *uses]}
    known = Dictionary({("SHOP", "LATE_FEE"): source} | (more_sources or {}), depends)
    return describe(rows, known)


def test_a_simple_function_can_be_tested():
    target = described()
    assert target.problem is None and target.gaps == []
    assert (target.name, target.call) == ("SHOP.LATE_FEE", '"SHOP"."LATE_FEE"')
    assert (target.names, target.types, target.returns) == (["p_days"], ["numeric"], "numeric")


@pytest.mark.parametrize(
    "code",
    ["PRAGMA AUTONOMOUS_TRANSACTION;", "EXECUTE IMMEDIATE 'x';", "x := DBMS_SQL.OPEN_CURSOR;", "OPEN c FOR 'x';",
     "OPEN c FOR v_sql;"],
)  # fmt: skip
def test_code_that_could_save_changes_is_refused(code):
    """An autonomous transaction can commit even from inside a read-only query."""
    assert "save" in described(FEE.replace("BEGIN", f"BEGIN {code}")).problem
    inner = {("SHOP", "INNER"): f"FUNCTION inner RETURN NUMBER IS BEGIN {code} RETURN 1; END;"}
    assert "save" in described(uses=[("FUNCTION", "SHOP", "INNER", None)], more_sources=inner).problem
    assert described(FEE.replace("BEGIN", f"BEGIN -- {code}")).problem is None  # only a comment


@pytest.mark.parametrize(
    "use",
    [("FUNCTION", "SHOP", "HIDDEN", None), ("PACKAGE", "SHOP", "HIDDEN", None), ("PACKAGE", "SYS", "UTL_HTTP", None),
     ("TABLE", "SHOP", "FAR", "OTHER_DB")],
)  # fmt: skip
def test_code_that_we_cannot_see_into_is_refused(use):
    assert described(uses=[use]).problem


def test_what_was_not_varied_is_named():
    code = FEE.replace("BEGIN", "BEGIN SELECT rate INTO r FROM fees; IF SYSDATE > d THEN x; UPDATE fees SET y;")
    gaps = " ".join(described(code, uses=[("TABLE", "SHOP", "FEES", None)]).gaps)
    for expected in ("SHOP.FEES", "today", "row is missing", "changes data"):
        assert expected in gaps, expected


def test_tables_behind_a_view_or_another_function_are_named_too():
    known = Dictionary(
        {("SHOP", "LATE_FEE"): FEE, ("SHOP", "INNER"): "FUNCTION inner RETURN NUMBER IS BEGIN RETURN 1; END;"},
        {("SHOP", "LATE_FEE"): [("FUNCTION", "SHOP", "INNER", None)], ("SHOP", "INNER"): [("VIEW", "SHOP", "V", None)],
         ("SHOP", "V"): [("TABLE", "SHOP", "DEEP", None)]},
    )  # fmt: skip
    rows = [argument(0, "NUMBER", in_out="OUT"), argument(1, "NUMBER", "P_DAYS")]
    assert describe(rows, known).reads == ["SHOP.DEEP", "SHOP.V"]


@pytest.mark.parametrize(
    "rows",
    [[argument(0, "PL/SQL BOOLEAN"), argument(1, "NUMBER", "A")], [argument(0, "NUMBER"), argument(1, "TABLE", "A")],
     [argument(0, "NUMBER")], [argument(0, "NUMBER"), argument(1, "NUMBER", "A", in_out="IN/OUT")],
     [argument(0, "NUMBER", overload="1"), argument(1, "NUMBER", "A", overload="1")]],
)  # fmt: skip
def test_functions_that_cannot_be_called_say_why(rows):
    assert described(arguments=rows).problem


def test_the_address_is_split_without_showing_the_password():
    assert address("oracle://me:p%40ss@db.local:1521/FREEPDB1") == {
        "user": "me", "password": "p@ss", "dsn": "db.local:1521/FREEPDB1",
    }  # fmt: skip


def test_what_oracle_adds_when_it_compiles_does_not_block_a_function():
    """The second CI run refused every function because of this empty package. Other SYS packages stay refused."""
    assert described(uses=[("PACKAGE", "SYS", "SYS_STUB_FOR_PURITY_ANALYSIS", None)]).problem is None
    assert described(uses=[("PACKAGE", "SHOP", "SYS_STUB_FOR_PURITY_ANALYSIS", None)]).problem  # only Oracle's own


@pytest.mark.parametrize("query", [ARGUMENTS, SOURCES, DEPENDENCIES])
def test_a_list_is_a_query_or_values_but_never_both(query):
    """Oracle refused IN (SELECT ..., 'PUBLIC') with ORA-00907 in the first CI run."""
    for inner in re.findall(r"IN \((SELECT[^)]*)\)", query):
        assert not re.search(r"'\s*,", inner), inner


class FakeOracle:
    """Notes the order of what is sent. Every query gives the same row."""

    def __init__(self):
        self.sent, self.bound = [], None

    def cursor(self):
        return self

    def __enter__(self):
        return self

    def __exit__(self, *_):
        return None

    def setinputsizes(self, *kinds):
        self.sent.append(f"{len(kinds)} types")

    def execute(self, sql, values=None):
        self.sent.append(sql)
        self.bound = values
        return self

    def fetchone(self):
        now = datetime(2026, 12, 27)
        return (Decimal(3), now) if self.bound else (now,)

    def rollback(self):
        self.sent.append("rollback")


def test_a_call_is_read_only_and_starts_after_a_rollback():
    """SET TRANSACTION must be the first statement of a transaction, also after we asked for the date."""
    target, db = described(), FakeOracle()
    env = {"p_days": Decimal(3)}
    sandbox = TargetSandbox(db, target, as_harness(target, env))
    outcome = sandbox.run(env, sandbox.today())
    assert outcome.kind == "ok" and outcome.values == {"result": Decimal(3)}
    assert db.sent == [
        "SELECT TRUNC(SYSDATE) FROM dual", "rollback", "SET TRANSACTION READ ONLY", "1 types",
        'SELECT "SHOP"."LATE_FEE"(:1), TRUNC(SYSDATE) FROM dual', "rollback",
    ]  # fmt: skip
    assert sandbox.today() == date(2026, 12, 27)

"""Cleaning of source files, and the catalogue that is built on them."""

from datetime import date

import pytest

from core import harness as catalog
from core.rows import base_rows, object_sql
from core.sources import CACHE, blank_comments, clean, oracle_files, statements
from oracle.preflight import commits
from scripts import build_sandbox

needs_source = pytest.mark.skipif(not CACHE.exists(), reason="run scripts/fetch_adempiere.py first")


def test_clean_fixes_line_endings_and_reports_them():
    text, problems = clean(b"\xef\xbb\xbfa\r\nb")
    assert text == "a\nb\n"
    assert problems == ["byte order mark", "Windows line endings", "no newline at the end"]


def test_clean_reads_files_that_are_not_utf8():
    text, problems = clean(b"-- caf\xe9\n")
    assert text == "-- café\n"
    assert problems == ["not UTF-8 (read as cp1252)"]


def test_blank_comments_keeps_every_line_in_place():
    code = "a -- one\n/* two\nthree */ b 'x -- y'\n"
    blanked = blank_comments(code)
    assert blanked.count("\n") == code.count("\n")
    assert len(blanked) == len(code)
    assert "one" not in blanked and "three" not in blanked and "'x -- y'" in blanked


def test_statements_split_only_on_a_line_with_just_a_slash():
    assert statements("a := b / c;\n/\nnext;\n / \n") == ["a := b / c;", "next;"]


def test_today_is_resolved():
    today = date(2026, 3, 1)
    assert catalog.resolve("today", today) == today
    assert catalog.resolve("today-3", today) == date(2026, 2, 26)
    assert catalog.resolve("today+7", today) == date(2026, 3, 8)
    assert catalog.resolve("todays", today) == "todays"


def test_there_are_15_units_with_harnesses():
    assert list(catalog.units()) == list(catalog.harnesses())
    assert len(catalog.harnesses()) == 15


@needs_source
def test_all_64_files_are_found():
    assert len(oracle_files()) == 64


@needs_source
def test_every_harness_file_is_valid():
    good, bad = catalog.load_harnesses()
    assert bad == {} and len(good) == 15


@needs_source
@pytest.mark.parametrize("name", list(catalog.harnesses()))
def test_harness_rows(name):
    """Every place points to a base row. Rows that depend on today are always set again before a run."""
    harness = catalog.harnesses()[name]
    places = {v.set for v in harness.variables.values() if v.set}
    for spot in places | {o.from_ for o in harness.observe.values() if "@" in o.from_}:
        table, _, _, key = catalog.place(spot)
        assert table in harness.tables
        assert key in base_rows()[table], f"{spot}: no such row"
    for table, rows in harness.rows.items():
        for row in rows:
            for column, value in row.items():
                if str(value).startswith("today"):
                    assert f"{table}.{column}@{row[catalog.key_column(table)]}" in places


@needs_source
def test_harness_arguments_match_the_source():
    """A misspelt argument would only show up on Oracle."""
    for name, unit in catalog.units().items():
        code = blank_comments(object_sql(unit["path"]))
        header = code.split("(", 1)[1].split(")", 1)[0]
        in_code = {part.split()[0].upper() for part in header.split(",")}
        call = catalog.harnesses()[name].call
        assert in_code == set(call.args) | set(call.out), name


@needs_source
def test_reset_mode_matches_the_code():
    """Code that commits, itself or through a call, must use restore mode (PRD 12.3)."""
    for name, harness in catalog.harnesses().items():
        assert (harness.reset == "restore") == commits(name), name


@needs_source
def test_objects_are_created_after_what_they_need():
    order = [name for name, _ in build_sandbox.objects()]
    for before, after in [
        ("nextID", "nextidfunc"),
        ("charAt", "C_INVOICE_V"),
        ("C_INVOICE_V", "invoiceOpen"),
    ]:
        assert order.index(before) < order.index(after)


@needs_source
def test_views_lose_their_semicolon_and_functions_keep_it():
    objects = dict(build_sandbox.objects())
    assert not objects["C_INVOICE_V"].rstrip().endswith(";")
    assert objects["acctBalance"].rstrip().endswith(";")


@needs_source
def test_table_conversion_follows_the_prd():
    sql = build_sandbox.create_table("AD_SEQUENCE")
    for part in (
        "AD_SEQUENCE_ID NUMBER(10)",
        "NAME VARCHAR2(60 CHAR)",
        "ISACTIVE CHAR(1) DEFAULT 'Y'",
        "CREATED DATE DEFAULT SYSDATE",
        "PRIMARY KEY (AD_SEQUENCE_ID)",
    ):
        assert part in sql
    assert "NOT NULL" not in sql and "REFERENCES" not in sql


@needs_source
def test_unknown_columns_are_refused():
    with pytest.raises(ValueError, match="unknown columns"):
        build_sandbox.insert_row("C_CURRENCY", {"NOPE": 1})

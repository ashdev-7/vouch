"""Cleaning of source files, and the catalogue that is built on them."""

import re
from datetime import date

import pytest

from scripts import build_sandbox, catalog
from scripts.sources import CACHE, COMMITTING, blank_comments, clean, oracle_files, statements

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
    assert [u["name"] for u in catalog.units()["units"]] == list(catalog.harnesses())
    assert len(catalog.harnesses()) == 15


@needs_source
def test_all_64_files_are_found():
    assert len(oracle_files()) == 64


@needs_source
@pytest.mark.parametrize("name", list(catalog.harnesses()))
def test_harness_is_consistent(name):
    harness = catalog.harnesses()[name]
    used = {v[1:] for v in harness["call"]["args"].values() if isinstance(v, str) and v.startswith("$")}
    tables = catalog.model()
    for key, variable in harness["variables"].items():
        assert "set" in variable or "arg" in variable, key
        assert ("arg" in variable) == (key in used), f"{key}: arg and call.args disagree"
        if "arg" in variable:
            assert harness["call"]["args"][variable["arg"]] == f"${key}"
        assert variable["base"] is not None or variable.get("nullable"), key
    places = [v["set"] for v in harness["variables"].values() if "set" in v]
    places += [o["from"] for o in harness["observe"].values() if "@" in o["from"]]
    for spot in places:
        table, column, row = re.fullmatch(r"(\w+)\.(\w+)@(\d+)", spot).groups()
        assert table in harness["tables"]
        assert column in {c.name for c in tables[table]}
        assert int(row) in catalog.base_rows()[table], f"{spot}: no such row"
    assert set(harness["smoke"]) == set(harness["observe"])


@needs_source
def test_harness_arguments_match_the_source():
    """A misspelt argument would only show up on Oracle."""
    for unit in catalog.units()["units"]:
        code = blank_comments(catalog.object_sql(unit["path"]))
        header = code.split("(", 1)[1].split(")", 1)[0]
        in_code = {part.split()[0].upper() for part in header.split(",")}
        call = catalog.harnesses()[unit["name"]]["call"]
        assert in_code == set(call["args"]) | set(call.get("out", {})), unit["name"]


@needs_source
def test_reset_mode_matches_the_code():
    """Code that commits, itself or through a call, must use restore mode (PRD 12.3)."""
    spec = catalog.units()
    items = {u["name"]: u for u in spec["units"]} | spec["helpers"]

    def commits(name: str) -> bool:
        item = items[name]
        own = bool(COMMITTING.search(blank_comments(catalog.object_sql(item["path"]), strings=True)))
        return own or any(commits(other) for other in item.get("needs", []) + item.get("helpers", []))

    for name, harness in catalog.harnesses().items():
        assert (harness["reset"] == "restore") == commits(name), name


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

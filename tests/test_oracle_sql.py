"""Every name that is written into a statement is checked first. Needs no database."""

from pathlib import Path

import pytest

from core.harness import harnesses, model
from core.names import plain
from oracle import sandbox, sql

BAD = ["", "A B", 'A"', "A;", "A--", "1A", "A'", "A.B", "A\n", "(SELECT 1 FROM dual)", "É", "A" * 129]


@pytest.mark.parametrize("name", BAD)
@pytest.mark.parametrize(
    "build",
    [
        plain,
        sql.make_copy,
        sql.use_schema,
        lambda name: sql.set_user(name, "long_enough_1", exists=False),
        lambda name: sql.allow(("CREATE SESSION",), name),
        lambda name: sql.give_space("VOUCH_OWNER", name),
        sandbox.put_back,
        lambda name: sandbox.read_one(name, "A", "B"),
        lambda name: sandbox.read_one("T", name, "B"),
        lambda name: sandbox.read_one("T", "A", name),
        lambda name: sandbox.read_all("T", ["A", name], "A"),
        lambda name: sandbox.read_all("T", ["A"], name),
    ],
)
def test_a_name_that_is_not_plain_is_refused(build, name):
    with pytest.raises(ValueError):
        build(name)


def test_plain_names_give_the_same_statements_as_before():
    assert sql.make_copy("C_Invoice") == "CREATE TABLE PB_C_Invoice AS SELECT * FROM C_Invoice"
    assert sandbox.put_back("C_Invoice") == (
        "DELETE FROM C_Invoice",
        "INSERT INTO C_Invoice SELECT * FROM PB_C_Invoice",
    )
    assert sandbox.read_one("T", "A", "K") == "SELECT A FROM T WHERE K = :1"
    assert sandbox.read_all("T", ["A", "B"], "K") == "SELECT A, B FROM T ORDER BY K"
    assert sql.drop("TABLE", "My table") == 'DROP TABLE "My table" CASCADE CONSTRAINTS PURGE'
    assert sql.drop("VIEW", "V") == 'DROP VIEW "V"'
    assert sql.set_user("U", "long_enough_1", exists=True) == 'ALTER USER U IDENTIFIED BY "long_enough_1"'
    assert sql.allow(("CREATE SESSION", "CREATE TABLE"), "U") == "GRANT CREATE SESSION, CREATE TABLE TO U"
    assert sql.call_today('"SHOP"."PKG"."Net price"', 2) == (
        'SELECT "SHOP"."PKG"."Net price"(:1, :2), TRUNC(SYSDATE) FROM dual'
    )


@pytest.mark.parametrize("path", ["F", '"F"', '"S"."F" x', '"S"."F"; DROP', '"S".F', '"S"."a"b"', '"S".""'])
def test_only_a_quoted_function_is_called(path):
    with pytest.raises(ValueError):
        sql.call_today(path, 1)


@pytest.mark.parametrize("name", ["", 'a"b', "a\0b", "A" * 129])
def test_a_name_cannot_end_its_own_quotes(name):
    with pytest.raises(ValueError):
        sql.quoted(name)


def test_other_ways_in_are_closed():
    with pytest.raises(ValueError):
        sql.drop("USER", "SYSTEM")
    with pytest.raises(ValueError):
        sql.allow(("CREATE SESSION; DROP",), "U")
    for password in ["short", 'long_enough"_1', "long enough 1", "long_enough_1\n"]:
        with pytest.raises(ValueError):
            sql.set_user("U", password, exists=False)


def test_the_local_page_server_has_no_fixed_password():
    code = Path("scripts/dev_server.py").read_text(encoding="utf-8")
    assert "-local" not in code and "secrets.token" in code


def test_all_our_own_names_are_plain():
    """So the check can only ever stop a name that somebody has slipped in."""
    for table, columns in model().items():
        assert plain(table) and all(plain(column.name) for column in columns)
    for harness in harnesses().values():
        assert harness.call.function is None or plain(harness.call.function)
        assert all(plain(column) for rows in harness.rows.values() for row in rows for column in row)

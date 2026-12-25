"""The schema on an empty database. Creates a database of its own and drops it, never touches the app's."""

import os
import uuid

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

from scripts.migrate import migrate

URL = os.environ.get("DATABASE_URL")
pytestmark = [pytest.mark.postgres, pytest.mark.skipif(not URL, reason="needs DATABASE_URL")]


@pytest.fixture
def empty_database():
    name = f"praman_test_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(URL, autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE {name}")
        yield make_conninfo(URL, dbname=name)
        admin.execute(f"DROP DATABASE {name} WITH (FORCE)")


def test_migrations_apply_once(empty_database):
    assert "001_init.sql" in migrate(empty_database)
    assert migrate(empty_database) == []


def test_unknown_roles_are_refused(empty_database):
    migrate(empty_database)
    with psycopg.connect(empty_database) as db, pytest.raises(psycopg.errors.CheckViolation):
        db.execute("INSERT INTO app_user (username, password_hash, role) VALUES ('a', 'b', 'admin')")

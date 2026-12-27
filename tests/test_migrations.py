"""The schema on an empty database."""

import psycopg
import pytest

from scripts.migrate import migrate


def test_migrations_apply_once(empty_database):
    names = ["001_init.sql", "002_preflight_and_keys.sql", "003_claims.sql", "004_lease.sql", "005_not_tested.sql"]
    names += ["006_alert.sql", "007_retest.sql", "008_session.sql", "009_agent.sql", "010_verdicts.sql"]
    assert migrate(empty_database) == names
    assert migrate(empty_database) == []


def test_unknown_roles_are_refused(empty_database):
    migrate(empty_database)
    with psycopg.connect(empty_database) as db, pytest.raises(psycopg.errors.CheckViolation):
        db.execute("INSERT INTO app_user (username, password_hash, role) VALUES ('a', 'b', 'admin')")

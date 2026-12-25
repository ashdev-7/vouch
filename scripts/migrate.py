"""Apply numbered SQL files from migrations/ once each, in order. Needs DATABASE_URL."""

import os
from pathlib import Path

import psycopg

MIGRATIONS = Path(__file__).resolve().parent.parent / "migrations"


def migrate(url: str) -> list[str]:
    """Apply what is missing, all in one transaction. Returns the names applied."""
    applied = []
    with psycopg.connect(url) as connection:
        connection.execute("SELECT pg_advisory_xact_lock(727001)")  # two starts at once must not collide
        connection.execute(
            "CREATE TABLE IF NOT EXISTS schema_migration "
            "(name text PRIMARY KEY, applied_at timestamptz NOT NULL DEFAULT now())"
        )
        done = {name for (name,) in connection.execute("SELECT name FROM schema_migration")}
        for path in sorted(MIGRATIONS.glob("[0-9]*.sql")):
            if path.name not in done:
                connection.execute(path.read_text(encoding="utf-8"))
                connection.execute("INSERT INTO schema_migration (name) VALUES (%s)", [path.name])
                applied.append(path.name)
    return applied


if __name__ == "__main__":
    print("Applied:", ", ".join(migrate(os.environ["DATABASE_URL"])) or "nothing new")

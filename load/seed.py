"""Make the people for the load test, in a database that holds only the recorded run. Never on a real site.

Writes load/visitors.csv (an address each) and load/members.csv (an address, a session, a run and a rule each)."""

import csv
import os
import random
import secrets
from pathlib import Path

from app.auth import COOKIE, Sessions, hasher, new_session
from app.config import Settings, load
from app.db import Database

HERE = Path(__file__).parent


def main(people: int) -> None:
    settings = load()
    if settings.public or not settings.database_url.endswith("/load"):
        raise SystemExit("Only for a database called load")
    db = Database(settings.database_url)
    db.open()
    write_people(db, settings, people)
    db.close()


def write_people(db: Database, settings: Settings, people: int) -> None:
    # Nobody types a password in this test: signing in is slow on purpose, and the login lock has its own tests.
    db.run(
        "INSERT INTO app_user (username, password_hash, role) SELECT 'load' || n, %s, 'engineer' "
        "FROM generate_series(1, %s) n ON CONFLICT DO NOTHING",
        [hasher.hash(secrets.token_hex(16)), people],
    )
    users = [row["id"] for row in db.all("SELECT id FROM app_user WHERE username LIKE 'load%%' ORDER BY id")]
    rules = db.all("SELECT id, run_id FROM rule r WHERE NOT EXISTS (SELECT 1 FROM rule c WHERE c.parent_id = r.id)")
    signer, pick = Sessions(settings).signer, random.Random(1)  # noqa: S311 (which page to open, not a secret)
    with (
        (HERE / "visitors.csv").open("w", newline="") as addresses,
        (HERE / "members.csv").open("w", newline="") as file,
    ):
        visitors, members = csv.writer(addresses), csv.writer(file)
        for n, user in enumerate(users):
            visitors.writerow([f"10.1.{n // 250}.{n % 250}"])
            rule = pick.choice(rules)
            session = f"{COOKIE}={signer.dumps(new_session(user))}"
            members.writerow([f"10.2.{n // 250}.{n % 250}", session, rule["run_id"], rule["id"]])


if __name__ == "__main__":
    main(int(os.environ.get("PEOPLE", "1000")))

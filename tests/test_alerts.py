"""Problems are found, told once, and never contain a secret."""

import json
from decimal import Decimal

import httpx
import pytest

from app.config import Settings
from app.db import Database, audit
from jobs.alerts import problems, tell
from scripts.migrate import migrate

HOOK = "https://hooks.example.com/services/very-secret"


@pytest.fixture
def db(empty_database):
    migrate(empty_database)
    database = Database(empty_database)
    database.open()
    yield database
    database.close()


def call(db, status="ok", cost="0", age="0 minutes"):
    db.run(
        "INSERT INTO ai_call (purpose, model, prompt_version, latency_ms, status, cost_usd, created_at) "
        "VALUES ('extract', 'm', 'p', 1, %s, %s, now() - %s::interval)",
        [status, cost, age],
    )


def settings(url=""):
    return Settings("dev", "x", "", alert_url=url, budget_day=Decimal(3), budget_project=Decimal(10))


def test_nothing_is_wrong_with_an_empty_or_a_healthy_system(db):
    assert problems(db, settings()) == {}
    for _ in range(9):
        call(db)
    call(db, "error")  # 1 of 10 is not alarming
    assert problems(db, settings()) == {}


def test_each_problem_is_found(db):
    for _ in range(4):
        call(db, cost="0.6")
    call(db, "timeout")
    user = db.one("INSERT INTO app_user (username, password_hash, role) VALUES ('a', 'x', 'engineer') RETURNING id")
    unit = db.one(
        "INSERT INTO code_unit (name, kind, source_path, commit_sha, source_text, content_hash) "
        "VALUES ('u', 'function', 'p', 'c', 's', 'h') RETURNING id"
    )
    for status, error, age in (
        ("queued", None, "11 minutes"),
        ("failed", "AI budget used up", "0"),
        ("failed", "Cancelled", "0"),
    ):
        run = db.one(
            "INSERT INTO run (id, started_by, status, config, budget_usd, created_at, finished_at, idempotency_key) "
            "VALUES (gen_random_uuid(), %s, 'running', '{}', 1, now() - %s::interval, now(), gen_random_uuid()::text) "
            "RETURNING id",
            [user["id"], age],
        )
        db.run(
            "INSERT INTO job (run_id, unit_id, step, status, error) VALUES (%s, %s, 'extract', %s, %s)",
            [run["id"], unit["id"], status, error],
        )
    audit(db, "vouch", "reset mismatch")
    found = problems(db, settings())
    assert set(found) == {"test data", "failed units", "AI errors", "AI budget, day", "queue"}
    assert found["failed units"].startswith("1 code unit")  # a cancelled one is not a failure
    assert "$2.40 of the $3" in found["AI budget, day"] and "11 minutes" in found["queue"]


def test_a_problem_is_sent_once_a_day_and_again_after_a_failed_attempt(db, caplog):
    call(db, cost="2.9")
    sent, answers = [], [500, 200]

    def receive(request):
        sent.append(json.loads(request.content)["text"])
        return httpx.Response(answers.pop(0))

    http = httpx.Client(transport=httpx.MockTransport(receive))
    assert tell(db, settings(HOOK), http) == 0
    assert "could not be sent" in caplog.text and "very-secret" not in caplog.text
    assert tell(db, settings(HOOK), http) == 1
    assert tell(db, settings(HOOK), http) == 0
    assert sent == ["Vouch: $2.90 of the $3 AI budget for the day is used"] * 2


def test_without_an_address_the_problem_is_still_kept(db):
    call(db, cost="2.9")
    assert tell(db, settings()) == 0
    assert db.one("SELECT problem, sent FROM alert") == {"problem": "AI budget, day", "sent": False}

"""Shared fixtures. Each test database is created for the test and dropped afterwards."""

import json
import os
import uuid
from pathlib import Path
from types import SimpleNamespace

import psycopg
import pytest
from psycopg.conninfo import make_conninfo

URL = os.environ.get("DATABASE_URL")
SAVED = json.loads((Path(__file__).parent / "data" / "ai-invoiceDiscount.json").read_text(encoding="utf-8"))


def new_database():
    if not URL:
        pytest.skip("needs DATABASE_URL")
    name = f"vouch_test_{uuid.uuid4().hex[:8]}"
    with psycopg.connect(URL, autocommit=True) as admin:
        admin.execute(f"CREATE DATABASE {name}")
        yield make_conninfo(URL, dbname=name)
        admin.execute(f"DROP DATABASE {name} WITH (FORCE)")
        admin.execute(f"DROP ROLE IF EXISTS {name}_run")


@pytest.fixture
def empty_database():
    yield from new_database()


@pytest.fixture(scope="session")
def trial_database():
    yield from new_database()


@pytest.fixture(scope="session")
def trial(trial_database):
    """ADempiere's PostgreSQL functions in place of Oracle."""
    from core.sources import CACHE
    from postgres.access import PostgresAccess

    if not (CACHE / "postgresql").exists():
        pytest.skip("run scripts/fetch_adempiere.py --postgres first")
    access = PostgresAccess(trial_database)
    assert access.is_awake()
    return access


@pytest.fixture(scope="session", autouse=True)
def only_the_first_round():
    """Tests of the site run each rule on 300 inputs and not on thousands. The larger round has its own tests, in
    test_deep.py and test_false_confidence.py, which call the engine directly."""
    from core.inputs import generate
    from core.judge import judge

    def attack(rule, harness, source, today, run, seed):
        return judge(rule, generate(harness, rule.trees(), source, today, seed), today, harness, run)

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr("jobs.steps.attack", attack)
        yield


GIVE_UP = {"why": "No single rule describes this", "action": "give_up", "inputs": [], "rule": None}


class FakeAi:
    """Stands in for the Anthropic SDK. `answers` are dicts, SDK errors or ready replies, used in order."""

    def __init__(self, *answers):
        self.answers, self.calls = list(answers), []
        self.messages = SimpleNamespace(create=self.create)

    def create(self, **request):
        self.calls.append(request)
        if not self.answers and "action" in request["output_config"]["format"]["schema"]["properties"]:
            return ai_reply(json.dumps(GIVE_UP))  # tests that are not about the agent need not script it
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer if isinstance(answer, SimpleNamespace) else ai_reply(json.dumps(answer))


def ai_reply(text: str, stop: str = "end_turn") -> SimpleNamespace:
    usage = SimpleNamespace(
        input_tokens=1000, output_tokens=2000, cache_read_input_tokens=1500, cache_creation_input_tokens=0
    )
    content = [SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)]
    return SimpleNamespace(stop_reason=stop, content=content, usage=usage)

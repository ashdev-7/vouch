"""Masked logs, and a refusal to start with weak settings."""

import json
import logging

import pytest

from app.config import load
from app.logs import JsonFormatter, mask

GOOD = {
    "APP_ENV": "public", "SECRET_KEY": "k" * 40, "DATABASE_URL": "postgresql://x", "VOUCH_LLM_KEY": "key",
    "GITHUB_TOKEN": "t", "GITHUB_RULEBOOK_REPO": "a/b", "DEMO_ENGINEER_PASSWORD": "engineer-pass-1",
    "DEMO_APPROVER_PASSWORD": "approver-pass-1",
}  # fmt: skip


@pytest.mark.parametrize(
    ("text", "secret"),
    [
        ("mail asha.rao@example.co.in now", "asha.rao"),
        ("call +91 98765 43210", "98765"),
        ("token github_pat_11ABC_def and ghp_abcDEF123", "ABC"),
        ("key sk-ant-api03-abc_DEF", "api03"),
        ("password=hunter22 next", "hunter22"),
        ('{"password": "hunter22"}', "hunter22"),
        ("Authorization: Bearer abc.def-123", "abc.def"),
        ("postgresql://user:hunter22@host/db", "hunter22"),
    ],
)
def test_secrets_are_masked(text, secret):
    assert secret not in mask(text)


def test_ordinary_text_is_kept():
    text = "GET /runs/3f2b8a10-1111-4222-8333-944455556666 2026-12-25 rules=12"
    assert mask(text) == text


def test_errors_are_masked_in_json():
    try:
        raise ValueError("password=hunter22")
    except ValueError as error:
        record = logging.LogRecord(
            "x", logging.ERROR, "", 1, "failed", None, (type(error), error, error.__traceback__)
        )
    line = json.loads(JsonFormatter().format(record))
    assert line["event"] == "failed" and "hunter22" not in line["error"]


def test_good_public_settings_start():
    assert load(GOOD).public


@pytest.mark.parametrize(
    "change",
    [
        {"SECRET_KEY": ""}, {"SECRET_KEY": "short"}, {"DATABASE_URL": ""}, {"SANDBOX_URL": "postgresql://x"},
        {"ALERT_WEBHOOK_URL": "http://example.com/hook"},
        {"VOUCH_AI": "claude-code"},
        {"DEMO_APPROVER_PASSWORD": "password"}, {"DEMO_APPROVER_PASSWORD": "engineer-pass-1"}, {"APP_ENV": "prod"},
    ],
)  # fmt: skip
def test_weak_public_settings_do_not_start(change):
    with pytest.raises(SystemExit) as stop:
        load(GOOD | change)
    assert "engineer-pass-1" not in str(stop.value)

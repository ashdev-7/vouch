"""AI calls through Claude Code on the developer's computer, without starting it."""

import json
import subprocess
from types import SimpleNamespace

import anthropic
import pytest

from ai import claude_code
from ai.claude_code import ClaudeCode

USAGE = {"input_tokens": 2, "output_tokens": 106, "cache_creation_input_tokens": 1226}
GOOD = {"stop_reason": "tool_use", "usage": USAGE, "structured_output": {"verdict": "true"}, "is_error": False}
REQUEST = {
    "model": "claude-haiku-5-5", "max_tokens": 10, "system": [{"type": "text", "text": "the prompt"}],
    "messages": [{"role": "user", "content": "the code"}],
    "output_config": {"effort": "medium", "format": {"type": "json_schema", "schema": {"type": "object"}}},
}  # fmt: skip


def call(monkeypatch, output):
    seen = {}

    def run(command, **options):
        seen.update(options, command=command)
        if isinstance(output, Exception):
            raise output
        return SimpleNamespace(stdout=output if isinstance(output, str) else json.dumps(output))

    monkeypatch.setattr(claude_code, "program", lambda: "claude")
    return seen, lambda: ClaudeCode(run).messages.create(**REQUEST)


def test_the_answer_looks_like_one_from_the_sdk(monkeypatch):
    _, ask = call(monkeypatch, GOOD)
    reply = ask()
    assert (reply.stop_reason, json.loads(reply.content[0].text)) == ("end_turn", {"verdict": "true"})
    assert (reply.usage.output_tokens, reply.usage.cache_read_input_tokens) == (106, 0)


def test_it_gets_no_tools_and_no_secrets(monkeypatch):
    monkeypatch.setenv("DATABASE_URL", "postgresql://secret")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "secret")
    seen, ask = call(monkeypatch, GOOD)
    ask()
    command = seen["command"]
    assert command[command.index("--tools") + 1] == "" and "--safe-mode" in command
    assert "secret" not in str(seen["env"]) and seen["input"] == "the code"


@pytest.mark.parametrize("bad", ["", "[]", GOOD | {"is_error": True, "result": "limit reached"}, {"usage": USAGE}])
def test_a_failed_call_is_an_error(monkeypatch, bad):
    with pytest.raises(anthropic.APIError):
        call(monkeypatch, bad)[1]()


def test_slow_and_refused_calls(monkeypatch):
    with pytest.raises(anthropic.APITimeoutError):
        call(monkeypatch, subprocess.TimeoutExpired("claude", 180))[1]()
    assert call(monkeypatch, GOOD | {"stop_reason": "refusal"})[1]().stop_reason == "refusal"

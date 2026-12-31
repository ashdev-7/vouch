"""Local use only: the AI calls go through Claude Code on this computer, so no API key is needed.

Has the one method of the Anthropic SDK that AiClient uses. Claude Code gets no tools, no settings of the
developer and an empty folder, so it sees only the prompt. The deployed app needs an API key.
"""

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from types import SimpleNamespace

import anthropic
import httpx

TIMEOUT_SECONDS = 180
KEEP = ("PATH", "HOME", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "SYSTEMROOT", "TEMP", "TMP", "COMSPEC", "LANG")
REQUEST = httpx.Request("POST", "https://claude-code.invalid")  # never sent. The SDK's errors need one


def program() -> str:
    found = shutil.which("claude")
    if not found:
        raise anthropic.APIConnectionError(message="Claude Code is not installed", request=REQUEST)
    # On Windows `claude` is a batch file, which would change quotes in the arguments. Use the program behind it.
    behind = Path(found).parent / "node_modules/@anthropic-ai/claude-code/bin/claude.exe"
    return str(behind if behind.exists() else found)


def as_text(content: str | list[dict]) -> str:
    return content if isinstance(content, str) else "\n".join(part["text"] for part in content)


class ClaudeCode:
    def __init__(self, run=subprocess.run):
        self.run = run
        self.messages = SimpleNamespace(create=self.create)

    def create(self, *, model: str, system: list, messages: list, output_config: dict, max_tokens: int):
        """max_tokens is not passed on: Claude Code has no such option."""
        command = [
            program(), "-p", "--model", model, "--effort", output_config["effort"],
            "--system-prompt", system[0]["text"], "--json-schema", json.dumps(output_config["format"]["schema"]),
            "--output-format", "json", "--tools", "", "--safe-mode", "--strict-mcp-config", "--no-session-persistence",
        ]  # fmt: skip
        # Our own secrets stay out, and so does an API key, which Claude Code would use and bill.
        env = {name: value for name, value in os.environ.items() if name.upper() in KEEP}
        with tempfile.TemporaryDirectory() as empty:
            try:
                done = self.run(
                    command, input=as_text(messages[0]["content"]), env=env, cwd=empty, capture_output=True,
                    encoding="utf-8", timeout=TIMEOUT_SECONDS, check=False,
                )  # fmt: skip
            except subprocess.TimeoutExpired as error:
                raise anthropic.APITimeoutError(request=REQUEST) from error
        return reply(done.stdout)


def reply(output: str) -> SimpleNamespace:
    """The same shape as an answer of the SDK."""
    try:
        data = json.loads(output)
        usage = {k: data["usage"][k] for k in ("input_tokens", "output_tokens")}
        usage |= {k: data["usage"].get(k, 0) for k in ("cache_read_input_tokens", "cache_creation_input_tokens")}
    except (ValueError, KeyError, TypeError) as error:
        raise anthropic.APIConnectionError(message="Claude Code gave no answer", request=REQUEST) from error
    if data.get("stop_reason") == "refusal":
        return SimpleNamespace(stop_reason="refusal", content=[], usage=SimpleNamespace(**usage))
    if data.get("is_error") or data.get("structured_output") is None:
        # For example the usage limit of the plan. The text can be shown: it holds no secret.
        raise anthropic.APIConnectionError(message=str(data.get("result"))[:200], request=REQUEST)
    block = SimpleNamespace(type="text", text=json.dumps(data["structured_output"]))
    return SimpleNamespace(stop_reason="end_turn", content=[block], usage=SimpleNamespace(**usage))

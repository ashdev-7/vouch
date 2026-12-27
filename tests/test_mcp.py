"""The connector as Claude Code starts it: another program, spoken to over stdin and stdout."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

import psycopg
import pytest

pytest.importorskip("mcp")
ROOT = Path(__file__).resolve().parent.parent
HELLO = {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "test", "version": "1"}}


def talk(url: str, folder: Path, *calls: tuple[str, dict]) -> tuple[list[str], list[dict]]:
    """Every line that came out, and the answers to the calls. No application database is named anywhere."""
    keep = {k: v for k, v in os.environ.items() if k.upper() in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "HOME")}
    env = keep | {"VOUCH_TARGET_URL": url, "VOUCH_RECORD": str(folder / "record.jsonl")}
    server = subprocess.Popen(
        [sys.executable, "-m", "connector.server"],
        cwd=ROOT, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, encoding="utf-8",
    )  # fmt: skip
    lines, answers = [], []

    def send(message: dict) -> None:
        server.stdin.write(json.dumps({"jsonrpc": "2.0", **message}) + "\n")
        server.stdin.flush()

    def ask(number: int, method: str, params: dict) -> dict:
        send({"id": number, "method": method, "params": params})
        for line in server.stdout:
            lines.append(line)
            message = json.loads(line)  # anything else on stdout would break the client here
            if message.get("id") == number:
                return message
        raise AssertionError("the server stopped")

    try:
        ask(0, "initialize", HELLO)
        send({"method": "notifications/initialized"})
        answers = [ask(n, method, params) for n, (method, params) in enumerate(calls, 1)]
    finally:
        server.stdin.close()
        lines += server.stdout.readlines()
        server.wait(10)
    return lines, answers


@pytest.mark.postgres
def test_a_whole_session_works_without_the_app_and_keeps_stdout_clean(trial, trial_database, tmp_path):
    with psycopg.connect(trial_database) as owner:
        owner.execute("CREATE FUNCTION mcp_fee(p_days int) RETURNS int LANGUAGE sql AS 'SELECT least(p_days, 45)'")
    rule = {"name": "mcp_fee", "when": "p_days > 0", "expect": "p_days", "example": {"arguments": {"p_days": "3"}}}
    try:
        lines, (tools, tested, unknown) = talk(
            trial.url,
            tmp_path,
            ("tools/list", {}),
            ("tools/call", {"name": "test_rule", "arguments": rule}),
            ("tools/call", {"name": "approve_rule", "arguments": {}}),
        )
    finally:
        with psycopg.connect(trial_database) as owner:
            owner.execute("DROP FUNCTION mcp_fee")
    assert all(json.loads(line)["jsonrpc"] == "2.0" for line in lines)
    names = {tool["name"] for tool in tools["result"]["tools"]}
    assert names and not any(re.search("approve|publish", name) for name in names)
    assert "DISPROVED" in json.dumps(tested)
    assert "error" in unknown or unknown["result"]["isError"]
    [entry] = (tmp_path / "record.jsonl").read_text(encoding="utf-8").splitlines()
    assert json.loads(entry)["approved_by"] is None


def test_the_connector_never_loads_the_web_app():
    """The app logs to stdout, which belongs to the protocol here."""
    code = (
        "import sys, connector.server; print([m for m in sys.modules if m.split('.')[0] in ('app', 'jobs', 'github')])"
    )
    done = subprocess.run([sys.executable, "-c", code], cwd=ROOT, capture_output=True, encoding="utf-8", check=True)
    assert done.stdout.strip() == "[]"

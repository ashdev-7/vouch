"""Claude Code with only Vouch's four tools, on a made-up shop that has nothing to do with ADempiere.

Usage: python evals/connector_trial.py <name of the result>
Needs Claude Code, TRIAL_ADMIN_URL (may create a database) and TRIAL_READER (a user that is no superuser).
Writes evals/results/connector-<name>.json with every step the agent took and every verdict Vouch recorded.
"""

import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from ai.claude_code import KEEP, program
from connector.server import find_rules
from core.sources import ROOT
from evals.tester import save

DATABASE, FUNCTION, MODEL = "vouch_shop", "refund_amount", "claude-sonnet-5-6"


def create_shop(admin_url: str, reader: str) -> str:
    with psycopg.connect(admin_url, autocommit=True) as admin:
        if not admin.execute("SELECT 1 FROM pg_database WHERE datname = %s", [DATABASE]).fetchone():
            admin.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(DATABASE)))
            with psycopg.connect(make_conninfo(admin_url, dbname=DATABASE)) as shop:
                shop.execute((ROOT / "evals" / "connector" / "shop.sql").read_text(encoding="utf-8"))
                shop.execute(sql.SQL("GRANT SELECT ON customer, orders TO {}").format(sql.Identifier(reader)))
    return make_conninfo(admin_url, dbname=DATABASE, user=reader)


def ask(url: str, folder: str) -> tuple[list[dict], float]:
    server = {
        "command": sys.executable, "args": ["-m", "connector.server"],
        "env": {"VOUCH_TARGET_URL": url, "VOUCH_RECORD": f"{folder}/record.jsonl", "PYTHONPATH": str(ROOT)},
    }  # fmt: skip
    command = [
        program(), "-p", "--model", MODEL, "--tools", "", "--allowedTools", "mcp__vouch__*", "--strict-mcp-config",
        "--mcp-config", json.dumps({"mcpServers": {"vouch": server}}), "--setting-sources", "", "--max-turns", "40",
        "--output-format", "stream-json", "--verbose", "--no-session-persistence",
    ]  # fmt: skip
    env = {name: value for name, value in os.environ.items() if name.upper() in KEEP}
    start = time.perf_counter()
    done = subprocess.run(
        command, input=find_rules(FUNCTION), env=env, cwd=folder, capture_output=True, encoding="utf-8", timeout=570
    )
    lines = [json.loads(line) for line in done.stdout.splitlines() if line.startswith("{")]
    if not lines:
        sys.exit(done.stderr[:500])
    return lines, round(time.perf_counter() - start, 1)


def main(name: str) -> None:
    url = create_shop(os.environ["TRIAL_ADMIN_URL"], os.environ["TRIAL_READER"])
    with tempfile.TemporaryDirectory() as folder:
        lines, seconds = ask(url, folder)
        record = Path(folder) / "record.jsonl"
        verdicts = record.read_text(encoding="utf-8").splitlines() if record.exists() else []
    steps, end = [], lines[-1]
    for line in lines:
        content = line.get("message", {}).get("content", []) if line["type"] in ("assistant", "user") else []
        for block in content if isinstance(content, list) else []:
            if block["type"] == "text":
                steps.append({"said": block["text"]})
            elif block["type"] == "tool_use":
                steps.append({"tool": block["name"], "input": block["input"]})
            elif block["type"] == "tool_result":
                steps.append({"result": block["content"]})
    result = {
        "model": MODEL, "function": FUNCTION, "seconds": seconds, "cost_usd": end.get("total_cost_usd"),
        "turns": end.get("num_turns"), "ended": end.get("subtype"),
        "tools_offered": next((line.get("tools") for line in lines if line.get("subtype") == "init"), None),
        "verdicts": [v for v in map(json.loads, verdicts) if v["tool"] == "test_rule"], "answer": end.get("result"), "steps": steps,
    }  # fmt: skip
    save(f"connector-{name}", result)
    print({key: result[key] for key in ("seconds", "cost_usd", "turns", "ended", "tools_offered")})
    for verdict in result["verdicts"]:
        print(verdict["status"], verdict["verdict"], "|", verdict["when"], "=>", verdict["expect"])
    print(result["answer"])


if __name__ == "__main__":
    main(sys.argv[1])

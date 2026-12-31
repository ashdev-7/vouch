"""Save one finished run to a file, and load it where there is no Oracle (PRD 12.1 and 25.1).

The file holds no source code. Units are matched by name and content hash.
"""

import gzip
import json
from datetime import UTC, datetime

from psycopg import sql
from psycopg.types.json import Jsonb

from app.db import Database
from core.judge import ENOUGH
from core.sources import ROOT

FILE = ROOT / "evals" / "recorded" / "run.json.gz"  # packed: 1 MB and not 15
RULE = (
    "id", "parent_id", "version", "title", "kind", "when_expr", "target", "expect_expr", "sentence", "cites",
    "origin", "status", "verdict", "verdict_why", "tries", "applicable", "not_tested", "created_at", "claim_id",
    "database", "scope", "domain", "evidence_key",
)  # fmt: skip
CLAIM = ("id", "position", "tool", "name", "wording", "line_start", "line_end", "their_confidence")
STEP = ("rule_id", "about", "turn", "action", "why", "seen", "created_at")
CALL = (
    "purpose", "model", "prompt_version", "input_tokens", "cached_tokens", "output_tokens", "cost_usd",
    "latency_ms", "status", "error", "created_at",
)  # fmt: skip


def read_file() -> dict:
    return json.loads(gzip.decompress(FILE.read_bytes()))


def write_file(data: dict) -> None:
    FILE.parent.mkdir(parents=True, exist_ok=True)
    FILE.write_bytes(gzip.compress(json.dumps(data, default=str, ensure_ascii=False).encode(), mtime=0))


def recorded_on() -> str:
    """The day the saved run was made, for the banner."""
    if not FILE.exists():
        return ""
    day = datetime.fromisoformat(read_file()["run"]["created_at"])
    return f"{day.day} {day:%B %Y}"


def export_run(db: Database, run_id, database: str) -> dict:
    """database: where the results came from. It is shown, so it must be true."""
    run = db.one("SELECT id, config, budget_usd, created_at, finished_at FROM run WHERE id = %s", [run_id])
    units = db.all(
        "SELECT u.id, u.name, u.content_hash, j.status, j.step, j.error FROM job j "
        "JOIN code_unit u ON u.id = j.unit_id WHERE j.run_id = %s ORDER BY j.id",
        [run_id],
    )
    rules = db.all("SELECT * FROM rule WHERE run_id = %s ORDER BY version, created_at", [run_id])
    links = db.all("SELECT ra.* FROM rule_attempt ra JOIN rule r ON r.id = ra.rule_id WHERE r.run_id = %s", [run_id])
    gaps = db.all("SELECT unit_id, attempt_id, description, cases FROM gap WHERE run_id = %s ORDER BY id", [run_id])
    claims = db.all("SELECT * FROM claim WHERE run_id = %s ORDER BY position", [run_id])
    needed = {x["attempt_id"] for x in links + gaps}
    attempts = db.all("SELECT * FROM attempt WHERE id = ANY(%s) ORDER BY id", [list(needed)])
    names = {u["id"]: u["name"] for u in units}
    for row in rules + gaps + attempts + claims:
        row["unit"] = names[row.pop("unit_id")]
    failed = {x["rule_id"] for x in links if x["verdict"] == "mismatch"}
    for rule in rules:
        if rule["status"] in ("approved", "rejected", "stale"):
            rule["status"] = tested_status(rule, rule["id"] in failed)
    steps = db.all(
        "SELECT s.* FROM agent_step s JOIN rule r ON r.id = s.rule_id WHERE r.run_id = %s ORDER BY s.id", [run_id]
    )
    calls = db.all("SELECT * FROM ai_call WHERE run_id = %s ORDER BY id", [run_id])
    return {
        "database": database,
        "exported_at": datetime.now(UTC),
        "run": run,
        "units": units,
        "rules": [{k: r[k] for k in (*RULE, "unit")} for r in rules],
        "claims": claims,
        "attempts": attempts,
        "links": links,
        "gaps": gaps,
        "steps": [{k: s[k] for k in STEP} for s in steps],
        "calls": [{k: c[k] for k in CALL} for c in calls],
    }


def tested_status(rule: dict, failed: bool) -> str:
    """What testing said, before a person decided. Decisions are not exported."""
    if failed:
        return "broken"
    if not rule["tries"]:
        return "cannot_test"
    return "held" if rule["applicable"] >= ENOUGH else "weak"


def load_run(db: Database, data: dict, unit_ids: dict[str, int], user_id: int) -> bool:
    """False if the run is already there. Refuses results that belong to other source code."""
    run = data["run"]
    with db.tx() as tx:
        if tx.execute("SELECT 1 FROM run WHERE id = %s", [run["id"]]).fetchone():
            return False
        for unit in data["units"]:
            found = tx.execute("SELECT content_hash FROM code_unit WHERE id = %s", [unit_ids[unit["name"]]]).fetchone()
            if found["content_hash"] != unit["content_hash"]:
                raise ValueError(f"The recorded results of {unit['name']} belong to other source code")
        tx.execute(
            "INSERT INTO run (id, started_by, status, config, budget_usd, created_at, finished_at) "
            "VALUES (%s, %s, 'ready', %s, %s, %s, %s)",
            [run["id"], user_id, Jsonb(run["config"] | {"tested_on": f"{data['database']}, recorded"}),
             run["budget_usd"], run["created_at"], run["finished_at"]],
        )  # fmt: skip
        for unit in data["units"]:
            tx.execute(
                "INSERT INTO job (run_id, unit_id, step, status, error) VALUES (%s, %s, %s, %s, %s)",
                [run["id"], unit_ids[unit["name"]], unit["step"], unit["status"], unit["error"]],
            )
        for claim in data["claims"]:
            unit_id = unit_ids[claim["unit"]]
            insert(tx, "claim", {k: claim[k] for k in CLAIM} | {"run_id": run["id"], "unit_id": unit_id})
        for rule in data["rules"]:
            insert(tx, "rule", {k: rule[k] for k in RULE} | {"run_id": run["id"], "unit_id": unit_ids[rule["unit"]]})
        ids = {}
        for attempt in data["attempts"]:
            row = tx.execute(
                "INSERT INTO attempt (unit_id, cache_key, input, outcome, result, blocks, duration_ms, "
                "created_at, database) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s) ON CONFLICT (cache_key) "
                "DO UPDATE SET cache_key = excluded.cache_key RETURNING id",
                [unit_ids[attempt["unit"]], attempt["cache_key"], Jsonb(attempt["input"]), attempt["outcome"],
                 Jsonb(attempt["result"]), attempt["blocks"], attempt["duration_ms"], attempt["created_at"],
                 attempt["database"]],
            ).fetchone()  # fmt: skip
            ids[attempt["id"]] = row["id"]
        for link in data["links"]:
            row = {k: link[k] for k in ("rule_id", "verdict", "expected", "minimal")}
            insert(tx, "rule_attempt", row | {"attempt_id": ids[link["attempt_id"]]})
        for gap in data["gaps"]:
            row = {"description": gap["description"], "cases": gap["cases"], "run_id": run["id"]}
            insert(tx, "gap", row | {"unit_id": unit_ids[gap["unit"]], "attempt_id": ids[gap["attempt_id"]]})
        for step in data.get("steps", []):  # runs saved before 27 December have none
            insert(tx, "agent_step", {k: step[k] for k in STEP})
        for call in data["calls"]:
            insert(tx, "ai_call", {k: call[k] for k in CALL} | {"run_id": run["id"]})
    return True


def insert(tx, table: str, row: dict) -> None:
    """Table and column names come from this file only, never from the data."""
    names, marks = sql.SQL(", ").join(map(sql.Identifier, row)), sql.SQL(", ").join(sql.Placeholder() * len(row))
    values = [Jsonb(v) if isinstance(v, dict | list) else v for v in row.values()]
    tx.execute(sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(sql.Identifier(table), names, marks), values)

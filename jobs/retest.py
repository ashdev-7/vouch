"""Test approved rules again, without AI: after a change of the code, or with new random inputs."""

import html
import uuid

from psycopg import Connection, sql
from psycopg.types.json import Jsonb

from app.db import Database
from core.harness import harnesses, source_text, units
from core.judge import parse_rule
from core.language import CannotTest
from core.render import sentence

COPIED = ("version", "title", "kind", "when_expr", "target", "expect_expr", "origin", "claim_id")


def rules_in_force(db: Database) -> list[dict]:
    """The newest approval of each rule, in date or out of date, with the result of its last retest."""
    return db.all(
        "SELECT DISTINCT ON (u.name, r.when_expr, r.target, r.expect_expr) r.*, u.name AS unit, d.decided_at, "
        "a.username, last.id AS last_id, last.run_id AS last_run, last.status AS last_status "
        "FROM rule r JOIN code_unit u ON u.id = r.unit_id JOIN decision d ON d.rule_id = r.id "
        "JOIN app_user a ON a.id = d.decided_by "
        "LEFT JOIN LATERAL (SELECT id, run_id, status FROM rule WHERE retest_of = r.id "
        "  ORDER BY created_at DESC LIMIT 1) last ON true "
        "WHERE r.status IN ('approved', 'stale') AND NOT EXISTS "
        "  (SELECT 1 FROM rule n WHERE n.retest_of = r.id AND n.status IN ('approved', 'stale')) "
        "ORDER BY u.name, r.when_expr, r.target, r.expect_expr, d.decided_at DESC"
    )


def copy_rules(tx: Connection, run_id, unit_ids: dict[str, int], rules: list[dict]) -> None:
    """Put approved rules into a new run, ready to be tested. The approved ones stay as they are."""
    for rule in rules:
        harness, source = harnesses()[rule["unit"]], source_text(units()[rule["unit"]]["path"])
        check = {"when": rule["when_expr"], "target": rule["target"], "expect": rule["expect_expr"]}
        try:
            shown, problem = sentence(parse_rule(check, harness), harness), None
        except CannotTest as error:
            shown, problem = rule["sentence"], str(error)
        values = {name: rule[name] for name in COPIED} | {
            "id": uuid.uuid4(), "run_id": run_id, "unit_id": unit_ids[rule["unit"]], "retest_of": rule["id"],
            "sentence": shown, "cites": Jsonb(follow(rule["cites"], source)),
            "status": "cannot_test" if problem else "testable",
            "verdict": "INSUFFICIENT_EVIDENCE" if problem else None,
            "verdict_why": Jsonb([problem]) if problem else None,
        }  # fmt: skip
        names = sql.SQL(", ").join(map(sql.Identifier, values))
        marks = sql.SQL(", ").join(map(sql.Placeholder, values))
        tx.execute(sql.SQL("INSERT INTO rule ({}) VALUES ({})").format(names, marks), values)


def follow(cites: list[dict], source: str) -> list[dict]:
    """Where the quoted lines are now. A quote that is gone, or is found twice, is left out."""
    lines = [" ".join(line.split()) for line in source.splitlines()]
    kept = []
    for cite in cites:
        quote = " ".join(html.unescape(cite["quote"]).split())
        places = [number for number, line in enumerate(lines, 1) if quote and quote in line]
        if cite["start"] in places:
            places = [cite["start"]]
        end = places[0] + cite["end"] - cite["start"] if len(places) == 1 else 0
        if 0 < end <= len(lines):
            kept.append(cite | {"start": places[0], "end": end})
    return kept

"""Store and reuse what the old program did, and what that says about each rule."""

import json
import threading
from collections.abc import Callable
from dataclasses import replace
from datetime import date

from psycopg.types.json import Jsonb

from app.db import Database, audit
from core.blind import gaps_of, scope_of
from core.confidence import coverage_limits, verdict_of
from core.evidence_key import code_version, evidence_key
from core.harness import Harness
from core.judge import Outcome, ParsedRule, Verdict
from core.values import cache_key, from_json, pack, to_json, unpack
from jobs.queue import hold
from postgres.sandbox import PORT_ONLY, only_the_port


class Evidence:
    """Runs inputs for one unit on one day. Rules share results through the attempt table (PRD 11.2)."""

    def __init__(self, db: Database, sandbox, unit: dict, harness: Harness, today: date, check_stop: Callable):
        self.db, self.sandbox, self.unit, self.harness = db, sandbox, unit, harness
        self.today, self.check_stop = today, check_stop
        self.code = code_version(harness.unit, sandbox.name)
        self.lock = threading.Lock()  # several investigations share one connection to the old program
        rows = db.all(
            "SELECT * FROM attempt WHERE unit_id = %s AND input->'today'->>'value' = %s",
            [unit["id"], today.isoformat()],
        )
        self.known = {row["cache_key"]: outcome_of(row) for row in rows}

    def past(self) -> list[tuple[dict, Outcome]]:
        """Every result known for this code on this day."""
        rows = self.db.all("SELECT * FROM attempt WHERE cache_key = ANY(%s) ORDER BY id", [list(self.known)])
        return [(input_of(row)[0], outcome_of(row)) for row in rows if row["cache_key"] == self.key(input_of(row)[0])]

    def key(self, env: dict) -> str:
        code = f"{self.sandbox.name} {self.unit['content_hash']} {self.code}"
        return cache_key(code, self.harness.digest, env, self.today)

    def run(self, env: dict, fresh: bool = False) -> Outcome:
        with self.lock:
            return self._run(env, fresh)

    def _run(self, env: dict, fresh: bool) -> Outcome:
        self.check_stop()
        if fresh:
            return self.sandbox.run(env, self.today)
        if (key := self.key(env)) in self.known:
            return self.known[key]
        outcome = self.sandbox.run(env, self.today)
        if outcome.kind == "timeout":
            return outcome  # it may be bad luck, so it is never reused
        row = self.db.one(
            "INSERT INTO attempt (unit_id, cache_key, input, outcome, result, duration_ms, database) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (cache_key) "
            "DO UPDATE SET cache_key = excluded.cache_key RETURNING id",
            [
                self.unit["id"], key, Jsonb(pack(env | {"today": self.today})), outcome.kind,
                Jsonb({"values": pack(outcome.values), "error": outcome.error, "detail": outcome.detail}),
                outcome.duration_ms, self.sandbox.name,
            ],
        )  # fmt: skip
        outcome.attempt_id = row["id"]
        self.known[key] = outcome
        return outcome


def outcome_of(row: dict) -> Outcome:
    result = row["result"]
    return Outcome(
        row["outcome"],
        unpack(result["values"]),
        result["error"],
        result["detail"],
        row["id"],
        row["duration_ms"],
    )


def input_of(row: dict) -> tuple[dict, date]:
    """(input, the date it ran on)."""
    env = unpack(row["input"])
    return env, env.pop("today")


def save_verdict(
    db: Database,
    job: dict,
    harness: Harness,
    rule: dict,
    parsed: ParsedRule,
    evidence: Evidence,
    verdict: Verdict,
    translation: list[str] | None = None,
) -> None:
    """The rule's status, verdict and evidence, in one transaction."""
    # differs: where the tested code gives other results. notes: what stands in for a part of the original.
    sandbox, today = evidence.sandbox, evidence.today
    database, differs, notes = sandbox.name, sandbox.differs, sandbox.notes
    if database == "postgres" and only_the_port(harness.unit, verdict):
        verdict = replace(verdict, status="cannot_test", blocked=True, reason=PORT_ONLY)
    not_tested = [*differs, *gaps_of(parsed, harness, verdict, today)]
    name, why = verdict_of(verdict, rule["version"] - 1, database, translation=translation, not_tested=not_tested)
    if verdict.timeouts:
        why = [*why, f"{verdict.timeouts} inputs ran out of time and were left out"]
    if verdict.status in ("unstable", "cannot_test") and verdict.reason not in why:
        why = [verdict.reason, *why]
    with db.tx() as tx:
        hold(tx, job)
        with tx.cursor() as cursor:
            cursor.executemany(
                "INSERT INTO rule_attempt (rule_id, attempt_id, verdict, expected, minimal) "
                "VALUES (%s, %s, %s, %s, %s) ON CONFLICT (rule_id, attempt_id) "
                "DO UPDATE SET minimal = rule_attempt.minimal OR excluded.minimal",
                [
                    [rule["id"], c.outcome.attempt_id, "match" if c.match else "mismatch",
                     Jsonb(to_json(c.expected)), c.minimal]
                    for c in verdict.checks if c.outcome.attempt_id
                ],
            )  # fmt: skip
        tx.execute(
            "UPDATE rule SET status = %s, verdict = %s, verdict_why = %s, tries = %s, applicable = %s, "
            "not_tested = %s, database = %s, scope = %s, domain = %s, evidence_key = %s "
            "WHERE id = %s AND status IN ('draft', 'testable')",
            [
                verdict.status,
                name,
                json.dumps(why),
                verdict.tries,
                verdict.applicable,
                Jsonb(not_tested),
                database,
                Jsonb([*scope_of(harness), *notes, *coverage_limits(None)]),
                Jsonb(verdict.domain),
                evidence_key(harness.unit, database),
                rule["id"],
            ],
        )
        if rule["retest_of"] and verdict.status == "broken":  # the approval no longer holds
            sql = "UPDATE rule SET status = 'stale' WHERE id = %s AND status = 'approved'"
            if tx.execute(sql, [rule["retest_of"]]).rowcount:
                audit(tx, "vouch", "approved rule broke", job["run_id"], rule_id=rule["retest_of"])


def failing_cases(db: Database, rule: dict) -> list[dict]:
    """[{input, today, expected, actual, outcome, minimal}] with the simplest case first."""
    rows = db.all(
        "SELECT a.*, ra.expected, ra.minimal FROM rule_attempt ra JOIN attempt a ON a.id = ra.attempt_id "
        "WHERE ra.rule_id = %s AND ra.verdict = 'mismatch' ORDER BY ra.minimal DESC, a.id",
        [rule["id"]],
    )
    cases = []
    for row in rows:
        env, today = input_of(row)
        cases.append(
            {
                "input": env,
                "today": today,
                "expected": from_json(row["expected"]),
                "outcome": outcome_of(row),
                "minimal": row["minimal"],
            }
        )
    return cases

"""The job table as a queue (PRD 14). Two workers can never hold the same job."""

import uuid

from psycopg import Connection
from psycopg.types.json import Jsonb

from app.db import Database, audit
from core.claims import Claim
from jobs.retest import copy_rules

MAX_TRIES = 3
STALE = "60 seconds"


class LostJob(Exception):
    """Another worker has this job now, so nothing more may be saved for it here."""


def start_run(
    tx: Connection,
    user: dict,
    unit_ids: dict[str, int],
    config: dict,
    budget,
    key: str,
    claims: list[Claim] = (),
    rules: list[dict] = (),
) -> uuid.UUID:
    """One run and one job per unit. The same key always gives the same run. claims: rules of another tool.
    rules: approved ones to test again."""
    row = tx.execute(
        "INSERT INTO run (id, started_by, status, config, budget_usd, idempotency_key) "
        "VALUES (%s, %s, 'queued', %s, %s, %s) ON CONFLICT (idempotency_key) DO NOTHING RETURNING id",
        [uuid.uuid4(), user["id"], Jsonb(config), budget, key],
    ).fetchone()
    if row is None:
        return tx.execute("SELECT id FROM run WHERE idempotency_key = %s", [key]).fetchone()["id"]
    for unit_id in unit_ids.values():
        tx.execute(
            "INSERT INTO job (run_id, unit_id, step, status) VALUES (%s, %s, %s, 'queued')",
            [row["id"], unit_id, "attack" if rules else "extract"],
        )
    copy_rules(tx, row["id"], unit_ids, rules)
    for position, claim in enumerate(claims, 1):
        tx.execute(
            "INSERT INTO claim (id, run_id, unit_id, position, tool, name, wording, line_start, line_end, "
            "their_confidence) VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [uuid.uuid4(), row["id"], unit_ids[claim.unit], position, config["source"]["tool"], claim.name,
             claim.wording, claim.start, claim.end, claim.confidence],
        )  # fmt: skip
    audit(tx, user["username"], "run started", row["id"], units=config["units"])
    return row["id"]


def claim(db: Database) -> dict | None:
    """The oldest waiting job, now marked as running."""
    with db.tx() as tx:
        job = tx.execute(
            "UPDATE job SET status = 'running', attempts = attempts + 1, lease = lease + 1, heartbeat_at = now() "
            "WHERE id = (SELECT id FROM job WHERE status = 'queued' ORDER BY id "
            "LIMIT 1 FOR UPDATE SKIP LOCKED) RETURNING *"
        ).fetchone()
        if job:
            tx.execute("UPDATE run SET status = 'running' WHERE id = %s AND status = 'queued'", [job["run_id"]])
        return job


def hold(tx: Connection, job: dict) -> None:
    """Call this first in every transaction that saves work. A worker that froze and woke up is refused."""
    sql = "SELECT 1 FROM job WHERE id = %s AND lease = %s AND status = 'running' FOR SHARE"
    if tx.execute(sql, [job["id"], job["lease"]]).fetchone() is None:
        raise LostJob(job["id"])


def heartbeat(db: Database, held: list[tuple[int, int]]) -> set[tuple[int, int]]:
    """Tell others that we are alive. held and the answer are (job, lease). Returns those whose run was cancelled."""
    rows = db.all(
        "UPDATE job SET heartbeat_at = now() FROM run, unnest(%s::bigint[], %s::int[]) AS held (id, lease) "
        "WHERE job.id = held.id AND job.lease = held.lease AND job.status = 'running' AND run.id = job.run_id "
        "RETURNING job.id, job.lease, run.status AS run_status",
        [[job for job, _ in held], [lease for _, lease in held]],
    )
    return {(row["id"], row["lease"]) for row in rows if row["run_status"] == "cancelled"}


def recover(db: Database) -> None:
    """After a crash: jobs without a heartbeat go back to the queue at the same step."""
    lost = f"status = 'running' AND heartbeat_at < now() - interval '{STALE}'"
    db.run(f"UPDATE job SET status = 'queued' WHERE {lost} AND attempts < {MAX_TRIES}")  # noqa: S608
    rows = db.all(
        f"UPDATE job SET status = 'failed', error = 'Stopped {MAX_TRIES} times without finishing' "  # noqa: S608
        f"WHERE {lost} RETURNING run_id"
    )
    for row in rows:
        finish_run(db, row["run_id"])


def next_step(db: Database, job: dict, step: str) -> None:
    with db.tx() as tx:
        hold(tx, job)
        tx.execute("UPDATE job SET step = %s WHERE id = %s", [step, job["id"]])


def give_back(db: Database, job: dict) -> None:
    """A planned stop is not a failure, so it does not use up a try."""
    db.run(
        "UPDATE job SET status = 'queued', attempts = greatest(attempts - 1, 0) "
        "WHERE id = %s AND lease = %s AND status = 'running'",
        [job["id"], job["lease"]],
    )


def close_rules(tx: Connection, run_id, reason: str) -> None:
    """Rules of units that will not be tested any more. Units that still run close their own."""
    tx.execute(
        "UPDATE rule r SET status = 'cannot_test', verdict = 'BLOCKED_BY_ENVIRONMENT', "
        "verdict_why = jsonb_build_array(%s::text) "
        "FROM job j WHERE j.run_id = r.run_id AND j.unit_id = r.unit_id AND j.status = 'failed' "
        "AND r.run_id = %s AND r.status IN ('draft', 'testable')",
        [reason, run_id],
    )


def finish_job(db: Database, job: dict, error: str | None = None) -> None:
    status = "failed" if error else "done"
    step = job["step"] if error else "done"
    with db.tx() as tx:
        hold(tx, job)
        tx.execute("UPDATE job SET status = %s, step = %s, error = %s WHERE id = %s", [status, step, error, job["id"]])
    finish_run(db, job["run_id"])


def finish_run(db: Database, run_id) -> None:
    """Ready when every job has ended and at least one is done. Failed if none is."""
    with db.tx() as tx:
        run = tx.execute("SELECT status FROM run WHERE id = %s FOR UPDATE", [run_id]).fetchone()
        states = [r["status"] for r in tx.execute("SELECT status FROM job WHERE run_id = %s", [run_id])]
        if run["status"] not in ("queued", "running") or {"queued", "running"} & set(states):
            return
        close_rules(tx, run_id, "This unit stopped before the rule was tested")
        ready = "done" in states
        tx.execute(
            "UPDATE run SET status = %s, error = %s, finished_at = now() WHERE id = %s",
            ["ready" if ready else "failed", None if ready else "Every unit failed", run_id],
        )


def cancel_run(db: Database, run_id, actor: str) -> bool:
    """New work stops at once. A unit that is running stops after its current input."""
    with db.tx() as tx:
        changed = tx.execute(
            "UPDATE run SET status = 'cancelled', finished_at = now() "
            "WHERE id = %s AND status IN ('queued', 'running')",
            [run_id],
        ).rowcount
        if changed:
            tx.execute(
                "UPDATE job SET status = 'failed', error = 'Cancelled' WHERE run_id = %s AND status = 'queued'",
                [run_id],
            )
            close_rules(tx, run_id, "The run was cancelled before the rule was tested")
            audit(tx, actor, "run cancelled", run_id)
        return bool(changed)

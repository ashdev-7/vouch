"""Tell a person when something is wrong: failed units, a failing AI service, spending, a stuck queue."""

import logging
from decimal import Decimal

import httpx

from app.config import Settings
from app.db import Database
from jobs.retest import rules_in_force

log = logging.getLogger("vouch.alerts")
SHARE_SPENT, SHARE_FAILED, FEWEST_CALLS, WAIT_MINUTES = Decimal("0.8"), 0.2, 5, 10


def problems(db: Database, settings: Settings) -> dict[str, str]:
    """What is wrong now, by a fixed name. Messages hold numbers only, never code, prompts or names."""
    seen = db.one(
        "SELECT (SELECT count(*) FROM job j JOIN run r ON r.id = j.run_id WHERE j.status = 'failed' "
        "  AND j.error IS DISTINCT FROM 'Cancelled' AND r.finished_at > now() - interval '1 day') AS failed, "
        "(SELECT count(*) FROM audit_event WHERE action = 'reset mismatch' "
        "  AND created_at > now() - interval '1 day') AS dirty, "
        "(SELECT extract(epoch FROM now() - min(r.created_at)) / 60 FROM job j JOIN run r ON r.id = j.run_id "
        "  WHERE j.status = 'queued') AS waiting"
    )
    calls = db.one(
        "SELECT coalesce(sum(cost_usd), 0) AS project, "
        "coalesce(sum(cost_usd) FILTER (WHERE created_at > now() - interval '1 day'), 0) AS day, "
        "count(*) FILTER (WHERE created_at > now() - interval '1 hour') AS calls, "
        "count(*) FILTER (WHERE created_at > now() - interval '1 hour' AND status <> 'ok') AS errors FROM ai_call"
    )
    found = {}
    if seen["dirty"]:
        found["test data"] = "The test data could not be restored after a test. Rebuild it before trusting new results"
    if stale := sum(rule["status"] == "stale" for rule in rules_in_force(db)):
        found["approved rules"] = f"{some(stale, 'approved rule')} out of date. Test again before relying on this"
    if seen["failed"]:
        found["failed units"] = f"{some(seen['failed'], 'code unit')} failed in the last 24 hours"
    if calls["calls"] >= FEWEST_CALLS and calls["errors"] >= SHARE_FAILED * calls["calls"]:
        found["AI errors"] = f"{calls['errors']} of {calls['calls']} AI calls failed in the last hour"
    for name, limit in (("day", settings.budget_day), ("project", settings.budget_project)):
        if calls[name] >= SHARE_SPENT * limit:
            found[f"AI budget, {name}"] = f"${calls[name]:.2f} of the ${limit} AI budget for the {name} is used"
    if (seen["waiting"] or 0) >= WAIT_MINUTES:
        found["queue"] = f"A run has waited {round(seen['waiting'])} minutes to start"
    return found


def some(n: int, thing: str) -> str:
    return f"{n} {thing}{'' if n == 1 else 's'}"


def tell(db: Database, settings: Settings, http: httpx.Client | None = None) -> int:
    """Send what is new today. A message that could not be sent is tried again at the next check."""
    for problem, message in problems(db, settings).items():
        db.run(
            "INSERT INTO alert (problem, message) VALUES (%s, %s) ON CONFLICT (problem, day) DO NOTHING",
            [problem, message],
        )
    if not settings.alert_url:
        return 0
    sent = 0
    with db.tx() as tx:  # the row lock keeps a second copy of the app from sending the same message
        waiting = tx.execute(
            "SELECT problem, message FROM alert WHERE NOT sent AND day = current_date FOR UPDATE SKIP LOCKED"
        ).fetchall()
        for row in waiting:
            try:
                reply = (http or httpx).post(settings.alert_url, json={"text": f"Vouch: {row['message']}"}, timeout=10)
                reply.raise_for_status()
            except httpx.HTTPError as error:
                log.warning("an alert could not be sent: %s", type(error).__name__)  # the address is a secret
                break
            tx.execute("UPDATE alert SET sent = true WHERE problem = %s AND day = current_date", [row["problem"]])
            sent += 1
    return sent

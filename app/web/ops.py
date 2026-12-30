"""Operations: every number here is calculated from logged rows (PRD 19)."""

import csv
import io
import json
import uuid
from datetime import UTC
from typing import Annotated

from fastapi import APIRouter, Depends, Request
from fastapi.responses import Response
from pydantic import BeforeValidator

from app.auth import current_user
from app.web.home import system, unit_rows
from app.web.pages import page
from jobs import alerts
from jobs.retest import rules_in_force

router = APIRouter()
OneRun = Annotated[uuid.UUID | None, BeforeValidator(lambda text: text or None)]  # "All runs" sends an empty value
CALLS = (
    "SELECT purpose, model, prompt_version, count(*) AS calls, count(*) FILTER (WHERE status <> 'ok') AS errors, "
    "sum(input_tokens + cached_tokens) AS input, sum(cached_tokens) AS cached, sum(output_tokens) AS output, "
    "sum(cost_usd) AS cost, "
    "round(percentile_cont(0.5) WITHIN GROUP (ORDER BY latency_ms)) AS p50, "
    "round(percentile_cont(0.95) WITHIN GROUP (ORDER BY latency_ms)) AS p95 "
    "FROM ai_call WHERE %(run)s::uuid IS NULL OR run_id = %(run)s GROUP BY 1, 2, 3 ORDER BY 1, 2, 3"
)
DATABASE = (
    "SELECT count(DISTINCT a.id) AS attempts, count(*) AS uses, "
    "round(avg(a.duration_ms), 1) AS average_ms, "
    "count(DISTINCT a.id) FILTER (WHERE a.created_at > now() - interval '1 minute') AS last_minute "
    "FROM rule_attempt ra JOIN attempt a ON a.id = ra.attempt_id JOIN rule r ON r.id = ra.rule_id "
    "WHERE %(run)s::uuid IS NULL OR r.run_id = %(run)s"
)


@router.get("/ops")
def show_ops(request: Request, run: OneRun = None, user: dict = Depends(current_user)):
    db, only = request.app.state.db, {"run": run}
    database = db.one(DATABASE, only)
    database["total"] = db.one("SELECT count(*) AS n FROM attempt")["n"]
    database["reused"] = round(100 * (1 - database["attempts"] / database["uses"])) if database["uses"] else None
    return page(
        request,
        "ops.html",
        title="System health",
        run=run,
        system=system(request, unit_rows(request, rules_in_force(db))),
        calls=db.all(CALLS, only),
        errors=db.all(
            "SELECT status, count(*) AS n FROM ai_call WHERE status <> 'ok' "
            "AND (%(run)s::uuid IS NULL OR run_id = %(run)s) GROUP BY status ORDER BY n DESC",
            only,
        ),
        database=database,
        jobs=db.all(
            "SELECT status, count(*) AS n FROM job WHERE %(run)s::uuid IS NULL OR run_id = %(run)s "
            "GROUP BY status ORDER BY status",
            only,
        ),
        waiting=db.one(
            "SELECT round(extract(epoch FROM now() - min(r.created_at))) AS seconds "
            "FROM job j JOIN run r ON r.id = j.run_id WHERE j.status = 'queued'"
        )["seconds"],
        spent=db.one(
            "SELECT coalesce(sum(cost_usd), 0) AS total, "
            "coalesce(sum(cost_usd) FILTER (WHERE created_at > now() - interval '1 day'), 0) AS day FROM ai_call"
        ),
        problems=alerts.problems(db, request.app.state.settings),
        settings=request.app.state.settings,
        events=db.all(
            "SELECT * FROM audit_event WHERE %(run)s::uuid IS NULL OR run_id = %(run)s ORDER BY id DESC LIMIT 50",
            only,
        ),
        runs=db.all("SELECT id, created_at FROM run ORDER BY created_at DESC LIMIT 20"),
    )


@router.get("/ops/audit.csv")
def export_audit(request: Request, run: OneRun = None, user: dict = Depends(current_user)) -> Response:
    """Who did what and when, for an auditor. Times are in UTC."""
    rows = request.app.state.db.all(
        "SELECT id, created_at, actor, action, run_id, detail FROM audit_event "
        "WHERE %(run)s::uuid IS NULL OR run_id = %(run)s ORDER BY id",
        {"run": run},
    )
    out = io.StringIO()
    table = csv.writer(out, lineterminator="\r\n")
    table.writerow(["id", "time", "who", "what", "run", "details"])
    for row in rows:
        detail = json.dumps(row["detail"], ensure_ascii=False)
        time = row["created_at"].astimezone(UTC).isoformat(timespec="seconds")
        table.writerow(
            [row["id"], time, plain(row["actor"]), plain(row["action"]), row["run_id"] or "", plain(detail)]
        )
    headers = {"Content-Disposition": 'attachment; filename="vouch-audit.csv"'}
    return Response(out.getvalue(), media_type="text/csv; charset=utf-8", headers=headers)


def plain(text: str) -> str:
    """A spreadsheet runs a cell that starts like a formula, so such a cell gets a quote in front."""
    return f"'{text}" if text.startswith(("=", "+", "-", "@", "\t", "\r")) else text

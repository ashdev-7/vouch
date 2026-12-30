"""The runs page and the page of one run."""

import secrets
import uuid
from decimal import Decimal

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse

from app.auth import Problem, approver, csrf, current_user
from app.config import RUNS_PER_DAY
from app.db import audit
from app.web.pages import page
from app.web.plain import TO_DECIDE, in_groups, steps_of
from app.web.sign import solid_rules
from core.harness import harnesses
from github.api import GitHubError
from github.publish import NothingApproved, publish
from jobs import queue

router = APIRouter()
NO_AI = "New checks are switched off, because this site has no AI key. Open a saved check instead"
GUESS = Decimal("0.02")  # per unit, used until there are real calls to learn from


@router.get("/runs")
def show_runs(request: Request, user: dict = Depends(current_user)):
    db = request.app.state.db
    units = db.all(
        "SELECT u.id, u.name, u.source_text, p.problem, p.checked_at, "
        "(SELECT max(r.created_at) FROM job j JOIN run r ON r.id = j.run_id "
        " JOIN code_unit o ON o.id = j.unit_id WHERE o.name = u.name) AS last_run "
        "FROM code_unit u LEFT JOIN preflight p ON p.unit_id = u.id WHERE u.id = ANY(%s) ORDER BY u.id",
        [list(request.app.state.unit_ids.values())],
    )
    for unit in units:
        harness = harnesses().get(unit["name"])
        unit["lines"] = len(unit["source_text"].splitlines())
        unit["tables"] = harness.tables if harness else []
        unit["description"] = harness.description if harness else ""
        if unit["checked_at"] is None:
            unit["problem"] = request.app.state.sandboxes.warning or "Not checked yet. The test database is waking up"
    past = db.all(
        "SELECT r.*, a.username, (SELECT count(*) FROM job WHERE run_id = r.id) AS units, "
        "(SELECT count(*) FROM rule x WHERE x.run_id = r.id "
        " AND NOT EXISTS (SELECT 1 FROM rule c WHERE c.parent_id = x.id)) AS rules "
        "FROM run r JOIN app_user a ON a.id = r.started_by ORDER BY r.created_at DESC LIMIT 20"
    )
    results = db.all(
        "SELECT r.run_id, r.status, r.verdict FROM rule r WHERE r.run_id = ANY(%s) "
        "AND NOT EXISTS (SELECT 1 FROM rule c WHERE c.parent_id = r.id)",
        [[run["id"] for run in past]],
    )
    for run in past:
        run["groups"] = in_groups([rule for rule in results if rule["run_id"] == run["id"]])
    return page(
        request,
        "runs.html",
        title="Checks",
        units=units,
        past=past,
        each=cost_per_unit(db),
        key=secrets.token_hex(16),
        no_ai=None if request.app.state.has_ai else NO_AI,
        import_key=secrets.token_hex(16),
    )


def cost_per_unit(db) -> Decimal:
    """The average so far, or a guess before the first run."""
    row = db.one(
        "SELECT sum(cost_usd) / nullif((SELECT count(*) FROM job WHERE step <> 'extract'), 0) AS each "
        "FROM ai_call WHERE run_id IS NOT NULL"
    )
    return row["each"] or GUESS


@router.get("/runs/estimate")
def estimate(request: Request, user: dict = Depends(current_user)):
    count = len(request.query_params.getlist("units"))
    each = cost_per_unit(request.app.state.db)
    return page(request, "_estimate.html", count=count, total=each * count)


@router.post("/runs", dependencies=[Depends(csrf)])
def start(
    request: Request,
    units: list[str] = Form([]),
    key: str = Form(min_length=16, max_length=64),
    user: dict = Depends(current_user),
):
    state = request.app.state
    chosen = [name for name in state.unit_ids if name in units]
    if not chosen or len(chosen) != len(set(units)):
        raise Problem(422, "Choose at least one function from the list")
    if set(chosen) - usable_units(request):
        raise Problem(409, "One of these functions cannot be tested at the moment")
    return begin(request, user, chosen, {"units": chosen, "seed": 1}, key)


def usable_units(request: Request) -> set[str]:
    state = request.app.state
    rows = state.db.all("SELECT unit_id FROM preflight WHERE problem IS NULL")
    good = {row["unit_id"] for row in rows}
    return {name for name, unit_id in state.unit_ids.items() if unit_id in good}


def begin(
    request: Request, user: dict, names: list[str], config: dict, key: str, claims=(), rules=()
) -> RedirectResponse:
    """Put the run in the queue, within the limits for one user. The same key leads to the same run.
    rules: approved ones to test again, which needs no AI."""
    state, db = request.app.state, request.app.state.db
    if not state.has_ai and not rules:
        raise Problem(409, NO_AI)
    config |= {"tested_on": state.sandboxes.label}
    if known := db.one("SELECT id FROM run WHERE idempotency_key = %s", [key]):
        return RedirectResponse(f"/runs/{known['id']}", 303)
    ids = {name: state.unit_ids[name] for name in names}
    with db.tx() as tx:
        tx.execute("SELECT 1 FROM app_user WHERE id = %s FOR UPDATE", [user["id"]])
        counts = tx.execute(
            "SELECT count(*) FILTER (WHERE status IN ('queued', 'running') AND started_by = %s) AS active, "
            "count(*) FILTER (WHERE created_at > now() - interval '1 day') AS today FROM run",
            [user["id"]],
        ).fetchone()
        if counts["active"]:
            raise Problem(409, "You already have a check in progress. Wait for it or cancel it")
        if state.settings.public and counts["today"] >= RUNS_PER_DAY:
            raise Problem(429, f"The public demo allows {RUNS_PER_DAY} checks a day. Look at an earlier one instead")
        run_id = queue.start_run(tx, user, ids, config, state.settings.budget_run, key, claims, rules)
    return RedirectResponse(f"/runs/{run_id}", 303)


def run_details(request: Request, run_id: uuid.UUID) -> dict:
    db = request.app.state.db
    run = db.one("SELECT r.*, a.username FROM run r JOIN app_user a ON a.id = r.started_by WHERE r.id = %s", [run_id])
    if run is None:
        raise Problem(404, "This check does not exist")
    jobs = db.all(
        "SELECT j.*, u.name, (SELECT count(*) FROM rule r WHERE r.run_id = j.run_id AND r.unit_id = j.unit_id "
        " AND NOT EXISTS (SELECT 1 FROM rule c WHERE c.parent_id = r.id)) AS rules "
        "FROM job j JOIN code_unit u ON u.id = j.unit_id WHERE j.run_id = %s ORDER BY j.id",
        [run_id],
    )
    counts = db.all(
        "SELECT status, count(*) AS n FROM rule r WHERE run_id = %s "
        "AND NOT EXISTS (SELECT 1 FROM rule c WHERE c.parent_id = r.id) GROUP BY status ORDER BY status",
        [run_id],
    )
    corrected = db.one("SELECT count(*) AS n FROM rule WHERE run_id = %s AND parent_id IS NOT NULL", [run_id])
    broke = db.one(
        "SELECT count(DISTINCT r.claim_id) AS n FROM rule r JOIN rule_attempt ra ON ra.rule_id = r.id "
        "WHERE r.run_id = %s AND r.origin = 'imported' AND ra.verdict = 'mismatch'",
        [run_id],
    )
    late = db.one(
        "SELECT count(*) AS n FROM decision d JOIN rule r ON r.id = d.rule_id "
        "JOIN audit_event e ON e.run_id = r.run_id AND e.action = 'publish finished' "
        "WHERE r.run_id = %s AND r.status = 'approved' AND d.decided_at > e.created_at",
        [run_id],
    )
    claims = db.one("SELECT count(*) AS n FROM claim WHERE run_id = %s", [run_id])
    cost = db.one("SELECT coalesce(sum(cost_usd), 0) AS n FROM ai_call WHERE run_id = %s", [run_id])
    gaps = db.all(
        "SELECT g.*, u.name FROM gap g JOIN code_unit u ON u.id = g.unit_id WHERE g.run_id = %s ORDER BY g.id",
        [run_id],
    )
    return {
        "run": run, "jobs": jobs, "counts": {c["status"]: c["n"] for c in counts}, "cost": cost["n"],
        "gaps": gaps, "corrected": corrected["n"], "claims": claims["n"], "late": late["n"], "broke": broke["n"],
        "active": run["status"] in ("queued", "running"),
        "asleep": request.app.state.worker.asleep_since is not None,
    }  # fmt: skip


@router.get("/runs/{run_id}")
def show_run(request: Request, run_id: uuid.UUID, show: str = "", user: dict = Depends(current_user)):
    details, db = run_details(request, run_id), request.app.state.db
    groups = in_groups(latest_rules(db, run_id))
    filled = [key for key, rules in groups.items() if rules]
    return page(
        request,
        "run.html",
        title="Check",
        groups=groups,
        show=show if show in filled else filled[0] if filled else None,
        steps=steps_of(details["run"], groups, caught(db, run_id)),
        solid=len(solid_rules(db, run_id)) if details["run"]["status"] in ("ready", "published") else 0,
        left=sum(len(groups[key]) for key in TO_DECIDE) if details["run"]["status"] in ("ready", "published") else 0,
        about={name: harness.description for name, harness in harnesses().items()},
        **details,
    )


def latest_rules(db, run_id) -> list[dict]:
    """The last version of each rule, in the order of the functions."""
    return db.all(
        "SELECT r.id, r.title, r.status, r.verdict, r.origin, u.name AS unit FROM rule r "
        "JOIN code_unit u ON u.id = r.unit_id WHERE r.run_id = %s "
        "AND NOT EXISTS (SELECT 1 FROM rule c WHERE c.parent_id = r.id) ORDER BY r.unit_id, r.created_at, r.id",
        [run_id],
    )


def caught(db, run_id) -> int:
    """Rules, in any version, that the old program contradicted."""
    return db.one(
        "SELECT count(DISTINCT ra.rule_id) AS n FROM rule_attempt ra JOIN rule r ON r.id = ra.rule_id "
        "WHERE r.run_id = %s AND ra.verdict = 'mismatch' AND r.parent_id IS NULL",
        [run_id],
    )["n"]


@router.get("/runs/{run_id}/progress")
def progress(request: Request, run_id: uuid.UUID, user: dict = Depends(current_user)):
    details = run_details(request, run_id)
    response = page(request, "_progress.html", **details)
    if not details["active"]:
        response.headers["HX-Refresh"] = "true"  # the run has ended, so show the finished page
    return response


@router.post("/runs/{run_id}/cancel", dependencies=[Depends(csrf)])
def cancel(request: Request, run_id: uuid.UUID, user: dict = Depends(current_user)):
    if not queue.cancel_run(request.app.state.db, run_id, user["username"]):
        raise Problem(409, "This check has already ended")
    return RedirectResponse(f"/runs/{run_id}", 303)


@router.post("/gaps/{gap_id}", dependencies=[Depends(csrf)])
def resolve_gap(request: Request, gap_id: int, resolution: str = Form(), user: dict = Depends(approver)):
    if resolution not in ("explained", "ignored"):
        raise Problem(422, "Choose explained or ignored")
    with request.app.state.db.tx() as tx:
        gap = tx.execute(
            "UPDATE gap SET resolution = %s, resolved_by = %s WHERE id = %s AND resolution IS NULL RETURNING run_id",
            [resolution, user["id"], gap_id],
        ).fetchone()
        if gap is None:
            raise Problem(409, "This was already handled")
        audit(tx, user["username"], "gap resolved", gap["run_id"], gap=gap_id, resolution=resolution)
    return RedirectResponse(f"/runs/{gap['run_id']}#gaps", 303)


@router.post("/runs/{run_id}/publish", dependencies=[Depends(csrf)])
def publish_run(request: Request, run_id: uuid.UUID, user: dict = Depends(current_user)):
    state = request.app.state
    try:
        publish(state.db, state.github, run_id, user)
    except NothingApproved as error:
        raise Problem(409, str(error)) from error
    except GitHubError as error:
        raise Problem(502, f"{error}. Your approvals are saved") from error
    return RedirectResponse(f"/runs/{run_id}", 303)

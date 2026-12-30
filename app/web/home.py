"""The first page: what needs a person now, how every code unit stands, and whether the system is well."""

import secrets

from fastapi import APIRouter, Depends, Request

from app.auth import current_user
from app.web.pages import page
from app.web.plain import in_groups, steps_of
from app.web.runs import caught, latest_rules
from core.harness import harnesses
from jobs import alerts
from jobs.retest import rules_in_force

router = APIRouter()
# The last version of each rule. A retest that held needs nobody while the first approval stands.
OPEN = (
    "FROM rule r JOIN run w ON w.id = r.run_id JOIN code_unit u ON u.id = r.unit_id "
    "LEFT JOIN rule before ON before.id = r.retest_of WHERE w.status IN ('ready', 'published') "
    "AND NOT EXISTS (SELECT 1 FROM rule c WHERE c.parent_id = r.id) "
    "AND NOT (r.status IN ('held', 'weak') AND before.status IS NOT DISTINCT FROM 'approved')"
)
WAITING = "r.status IN ('held', 'weak')"  # the others cannot be approved, so they wait for nobody


@router.get("/")
def show_home(request: Request, user: dict = Depends(current_user)):
    state, db = request.app.state, request.app.state.db
    in_force, problems = rules_in_force(db), alerts.problems(db, state.settings)
    problems.pop("approved rules", None)  # shown with a button instead
    units = unit_rows(request, in_force)
    return page(
        request,
        "home.html",
        title="Home",
        problems=problems,
        stale=sum(unit["stale"] for unit in units),
        approved=sum(unit["approved"] for unit in units),
        waiting=sum(unit["waiting"] for unit in units),
        caught=db.one("SELECT count(DISTINCT rule_id) AS n FROM rule_attempt WHERE verdict = 'mismatch'")["n"],
        units=units,
        usable=sum(not unit["problem"] for unit in units),
        to_review=db.all(
            f"SELECT w.id, w.created_at, count(*) AS n {OPEN} AND {WAITING} "
            "GROUP BY w.id ORDER BY w.created_at DESC LIMIT 5"
        ),
        latest=latest(db),
        active=db.all(
            "SELECT r.id, r.status, a.username, count(*) AS units, "
            "count(*) FILTER (WHERE j.status IN ('done', 'failed')) AS ended "
            "FROM run r JOIN job j ON j.run_id = r.id JOIN app_user a ON a.id = r.started_by "
            "WHERE r.status IN ('queued', 'running') GROUP BY r.id, a.username ORDER BY r.created_at"
        ),
        gaps=db.all(
            "SELECT g.run_id, count(*) AS n FROM gap g JOIN run w ON w.id = g.run_id "
            "WHERE g.resolution IS NULL AND w.status IN ('ready', 'published') "
            "GROUP BY g.run_id ORDER BY g.run_id LIMIT 5"
        ),
        spent=db.one(
            "SELECT coalesce(sum(cost_usd), 0) AS total, "
            "coalesce(sum(cost_usd) FILTER (WHERE created_at > now() - interval '1 day'), 0) AS day FROM ai_call"
        ),
        settings=state.settings,
        system=system(request, units),
        events=db.all("SELECT * FROM audit_event ORDER BY id DESC LIMIT 8"),
        key=secrets.token_hex(16),
    )


def latest(db) -> dict | None:
    """The newest check that was not stopped, with its four steps, for the top of the page."""
    run = db.one("SELECT * FROM run WHERE status NOT IN ('cancelled', 'failed') ORDER BY created_at DESC LIMIT 1")
    if run is None:
        return None
    groups = in_groups(latest_rules(db, run["id"]))
    return {"run": run, "steps": steps_of(run, groups, caught(db, run["id"]))}


@router.get("/guide")
def show_guide(request: Request):
    """How it works. Open to everybody, also before signing in."""
    return page(request, "guide.html", title="How it works")


def unit_rows(request: Request, in_force: list[dict]) -> list[dict]:
    """One row per code unit, with what can be tested and how its rules stand."""
    state = request.app.state
    rows = state.db.all(
        "SELECT u.name, p.problem, p.checked_at FROM code_unit u LEFT JOIN preflight p ON p.unit_id = u.id "
        "WHERE u.id = ANY(%s) ORDER BY u.id",
        [list(state.unit_ids.values())],
    )
    waiting = {
        row["name"]: row
        for row in state.db.all(
            f"SELECT u.name, count(*) FILTER (WHERE {WAITING}) AS waiting, "
            f"count(*) FILTER (WHERE r.status IN ('broken', 'unstable')) AS broken {OPEN} GROUP BY u.name"
        )
    }
    for row in rows:
        mine, harness = [r["status"] for r in in_force if r["unit"] == row["name"]], harnesses().get(row["name"])
        row["description"] = harness.description if harness else ""
        row["approved"], row["stale"] = mine.count("approved"), mine.count("stale")
        row["waiting"] = waiting.get(row["name"], {}).get("waiting", 0)
        row["broken"] = waiting.get(row["name"], {}).get("broken", 0)
        if row["checked_at"] is None:
            row["problem"] = "Not checked yet"
    return rows


def system(request: Request, units: list[dict]) -> list[tuple[str, bool, str]]:
    """(what, is it well, in words). Nothing here waits for another service, so the page stays fast."""
    state, worker = request.app.state, request.app.state.worker
    usable = sum(not unit["problem"] for unit in units)
    paused = state.has_ai and worker.ai.paused()
    alive = bool(worker.threads) and all(thread.is_alive() for thread in worker.threads)
    ai = "Paused after repeated errors" if paused else "Ready" if state.has_ai else "No key, so new checks are off"
    publishing = bool(state.github.token and state.github.repo)
    return [
        ("Test database", usable > 0, f"{usable} of {len(units)} functions can be tested"),
        ("Background worker", alive or not state.settings.worker, "Running" if alive else "Not running in this copy"),
        ("AI", state.has_ai and not paused, ai),
        ("GitHub", publishing, f"Pull requests go to {state.github.repo}" if publishing else "Not set up"),
        (
            "Alerts",
            bool(state.settings.alert_url),
            "Sent once a day each" if state.settings.alert_url else "Shown on this page only",
        ),
    ]

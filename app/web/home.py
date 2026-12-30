"""The first page: what needs a person now, how every code unit stands, and whether the system is well."""

import json
import secrets
from pathlib import Path

from fastapi import APIRouter, Request

from app.web.pages import page, same_for_all
from app.web.plain import TO_DECIDE, in_groups
from app.web.review import label_of, shown_cases
from app.web.runs import caught, latest_rules
from core.harness import harnesses
from jobs import alerts
from jobs.retest import rules_in_force

router = APIRouter()
BETS = json.loads((Path(__file__).parent.parent / "bets.json").read_text(encoding="utf-8"))  # scripts/make_bets.py
# The last version of each rule. A retest that held needs nobody while the first approval stands.
OPEN = (
    "FROM rule r JOIN run w ON w.id = r.run_id JOIN code_unit u ON u.id = r.unit_id "
    "LEFT JOIN rule before ON before.id = r.retest_of WHERE w.status IN ('ready', 'published') "
    "AND NOT EXISTS (SELECT 1 FROM rule c WHERE c.parent_id = r.id) "
    "AND NOT (r.status IN ('held', 'weak') AND before.status IS NOT DISTINCT FROM 'approved')"
)
WAITING = "r.status IN ('held', 'weak')"  # the others cannot be approved, so they wait for nobody


@router.get("/")
def show_home(request: Request):
    if request.state.user is None:
        return same_for_all(request, "landing.html", title="A lie detector for AI", bets=BETS)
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
        latest=latest(db, state.pictures),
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
        key=secrets.token_hex(16),
    )


def latest(db, pictures: dict) -> dict | None:
    """The newest check of an AI's rules that was not stopped, for the picture at the top of the page.

    The tests of a finished check never change, so what was read from them is kept in `pictures`."""
    run = db.one(
        "SELECT * FROM run WHERE status NOT IN ('cancelled', 'failed') AND config->'retest' IS NULL "
        "ORDER BY created_at DESC LIMIT 1"
    )
    if run is None:
        return None
    rules = latest_rules(db, run["id"])
    groups = in_groups(rules)
    picture = pictures.get(run["id"]) or {
        "caught": caught(db, run["id"]),
        "example": example(db, run["id"]),
        "beats": beats_of_check(db, run["id"]),
    }
    if run["status"] in ("ready", "published"):
        pictures.clear()
        pictures[run["id"]] = picture
    return picture | {
        "run": run,
        "rules": [rule for found in groups.values() for rule in found],
        "groups": groups,
        "tested": len(rules) - len(groups["untested"]),
        "left": sum(len(groups[key]) for key in TO_DECIDE),
    }


def beats_of_check(db, run_id) -> str:
    """One beat for each rule that the AI wrote first: "x" if the old program contradicted it."""
    rows = db.all(
        "SELECT EXISTS (SELECT 1 FROM rule_attempt ra WHERE ra.rule_id = r.id AND ra.verdict = 'mismatch') AS wrong "
        "FROM rule r WHERE r.run_id = %s AND r.parent_id IS NULL AND r.applicable > 0 "
        "ORDER BY r.unit_id, r.created_at",
        [run_id],
    )
    return "".join("x" if row["wrong"] else "." for row in rows)


def example(db, run_id) -> dict | None:
    """The mistake that is easiest to understand: the one where the fewest things differ from a normal case."""
    broken = db.all(
        "SELECT r.*, u.name AS unit FROM rule r JOIN code_unit u ON u.id = r.unit_id WHERE r.run_id = %s "
        "AND EXISTS (SELECT 1 FROM rule c WHERE c.parent_id = r.id) ORDER BY u.id DESC, r.created_at",
        [run_id],
    )
    found = []
    for rule in broken:
        harness = harnesses()[rule["unit"]]
        if cases := shown_cases(db, rule, harness):
            fixed = db.one("SELECT id FROM rule WHERE parent_id = %s", [rule["id"]])["id"]
            about, target = harness.description, label_of(rule["target"], harness)
            found.append(cases[0] | {"about": about, "target": target, "rule": fixed})
    return min(found, key=lambda case: (len(case["changed"]), len(" ".join(case["changed"]))), default=None)


@router.get("/guide")
def show_guide(request: Request):
    """How it works. Open to everybody, also before signing in."""
    show = page if request.state.user else same_for_all
    return show(request, "guide.html", title="How it works")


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

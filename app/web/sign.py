"""Approve several rules at once: only those with full evidence, each one shown in full. Doubtful rules never appear
here. They are decided one at a time on the review page."""

import uuid
from itertools import groupby

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from psycopg.errors import UniqueViolation

from app.auth import Problem, approver, csrf, current_user
from app.web.pages import page
from app.web.plain import parts_of
from app.web.review import CLOSED, LATEST, check_allowed, record
from core.confidence import SUPPORTED
from core.harness import harnesses

router = APIRouter()


def solid_rules(db, run_id) -> list[dict]:
    """Supported, nothing known that was left untested, and not translated from the words of another tool."""
    return db.all(
        "SELECT r.*, u.name AS unit FROM rule r JOIN code_unit u ON u.id = r.unit_id "  # noqa: S608
        f"WHERE r.run_id = %s AND r.status = 'held' AND r.verdict = %s AND r.claim_id IS NULL AND {LATEST} "
        "AND coalesce(jsonb_array_length(r.not_tested), 0) = 0 ORDER BY u.id, r.created_at, r.id",
        [run_id, SUPPORTED],
    )


@router.get("/runs/{run_id}/sign")
def show(request: Request, run_id: uuid.UUID, user: dict = Depends(current_user)):
    db = request.app.state.db
    run = db.one("SELECT * FROM run WHERE id = %s", [run_id])
    if run is None:
        raise Problem(404, "This check does not exist")
    groups = []
    for unit, found in groupby(solid_rules(db, run_id), key=lambda rule: rule["unit"]):
        harness, rules = harnesses()[unit], list(found)
        notes = list(dict.fromkeys(note for rule in rules for note in rule["scope"] or []))
        rows = [{"rule": rule, "parts": parts_of(rule, harness)} for rule in rules]
        groups.append({"unit": unit, "about": harness.description, "notes": notes, "rows": rows})
    count = sum(len(group["rows"]) for group in groups)
    closed = CLOSED.get(run["status"])
    return page(request, "sign.html", title="Sign", run=run, groups=groups, count=count, closed=closed)


@router.post("/runs/{run_id}/sign", dependencies=[Depends(csrf)])
def sign(
    request: Request,
    run_id: uuid.UUID,
    rules: list[uuid.UUID] = Form([]),
    reason: str = Form("", max_length=2000),
    checked: str = Form(""),
    user: dict = Depends(approver),
):
    db, reason, chosen = request.app.state.db, reason.strip(), set(rules)
    if not chosen:
        raise Problem(422, "Choose at least one rule")
    if len(reason) < 5:
        raise Problem(422, "Give a reason of at least 5 characters")
    if checked != "yes":
        raise Problem(422, "To approve these rules, tick that you have read them and what was not tested")
    if chosen - {rule["id"] for rule in solid_rules(db, run_id)}:
        raise Problem(409, "One of these rules was decided already, or needs a closer look. Open the page again")
    try:
        with db.tx() as tx:  # all or none
            for rule_id in sorted(chosen):  # one order for everybody, so that two people cannot block each other
                rule = tx.execute("SELECT * FROM rule WHERE id = %s FOR UPDATE", [rule_id]).fetchone()
                check_allowed(tx, rule, "approved", True, set())
                record(tx, rule, "approved", reason, user)
    except UniqueViolation as error:
        raise Problem(409, "Already decided by someone else") from error
    return RedirectResponse(f"/runs/{run_id}", 303)

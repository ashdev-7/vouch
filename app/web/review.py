"""The review page: one rule at a time, the ones with the best evidence first."""

import uuid

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from psycopg.errors import UniqueViolation

from app.auth import Problem, approver, csrf, current_user
from app.db import audit
from app.web.pages import page
from app.web.plain import parts_of
from core.confidence import SUPPORTED
from core.harness import base_case, harnesses
from core.judge import differences
from core.values import show
from jobs.evidence import failing_cases
from jobs.steps import actual

router = APIRouter()
BLOCKED = {
    "broken": "The old program disagrees with this rule, so it cannot be approved",
    "unstable": "The old program gave different results for the same input, so this cannot be approved",
    "cannot_test": "There is no evidence for this rule, so it cannot be approved",
}
CLOSED = {
    "cancelled": "This check was cancelled, so its rules cannot be decided",
    "failed": "This check failed, so its rules cannot be decided",
}
LATEST = "NOT EXISTS (SELECT 1 FROM rule c WHERE c.parent_id = r.id)"
OPEN = ("held", "weak")  # the others cannot be approved, so they wait for nobody
ORDER = (
    f"CASE WHEN r.status = 'held' AND r.verdict = '{SUPPORTED}' THEN 1 WHEN r.status IN ('held', 'weak') THEN 2 "
    "WHEN r.status IN ('broken', 'unstable') THEN 3 WHEN r.status = 'cannot_test' THEN 4 ELSE 5 END, "
    "r.unit_id, r.created_at, r.id"
)


SAME = {  # an AI turned another tool's words into the check. A person compares the two, one question at a time
    "values": "Every number and date is the same",
    "columns": "It is about the same amounts and dates",
    "direction": "Before and after, more and less are the same way round",
    "conditions": "No condition is missing or added",
}


def needs_tick(rule: dict) -> bool:
    return rule["verdict"] != SUPPORTED or bool(rule["claim_id"] or rule["not_tested"] or rule["scope"])


def tick_text(rule: dict) -> str:
    """What the approver confirms, beyond the evidence."""
    if rule["claim_id"]:
        return "I have compared this with the original wording"
    if rule["not_tested"] or rule["scope"]:
        return "I have read what was not tested"
    return "I have checked this myself"


@router.get("/runs/{run_id}/review")
def show_review(
    request: Request,
    run_id: uuid.UUID,
    rule: uuid.UUID | None = None,
    saved: str = "",
    user: dict = Depends(current_user),
):
    db = request.app.state.db
    run = db.one("SELECT * FROM run WHERE id = %s", [run_id])
    if run is None:
        raise Problem(404, "This check does not exist")
    queue = db.all(f"SELECT r.* FROM rule r WHERE r.run_id = %s AND {LATEST} ORDER BY {ORDER}", [run_id])  # noqa: S608
    if not queue or run["status"] in ("queued", "running"):
        return page(request, "review_empty.html", title="Review", run=run)
    ids = [item["id"] for item in queue]
    if rule is not None and rule not in ids:
        raise Problem(404, "This rule is not in this check")
    open_rules = [item["id"] for item in queue if item["status"] in OPEN]
    if rule is None and not open_rules:
        return page(
            request, "review_empty.html", title="Review", run=run, finished=True, closed=CLOSED.get(run["status"])
        )
    place = ids.index(rule or open_rules[0])
    current = queue[place]
    return page(
        request,
        "review.html",
        title="Review",
        run=run,
        rule=current,
        place=place + 1,
        total=len(ids),
        queue=queue,
        left=len(open_rules),
        previous=ids[place - 1] if place else None,
        next=ids[place + 1] if place + 1 < len(ids) else None,
        saved=saved,
        closed=CLOSED.get(run["status"]),
        blocked=BLOCKED.get(current["status"]),
        tick=tick_text(current) if needs_tick(current) else None,
        same=SAME if current["claim_id"] else {},
        claim=db.one("SELECT * FROM claim WHERE id = %s", [current["claim_id"]]),
        decision=find_decision(db, current["id"]),
        approved_before=find_decision(db, current["retest_of"]),
        **details(db, current),
    )


def details(db, rule: dict) -> dict:
    """Everything the page says about one rule."""
    unit = db.one("SELECT * FROM code_unit WHERE id = %s", [rule["unit_id"]])
    harness = harnesses()[unit["name"]]
    earlier = earlier_versions(db, rule)
    first = earlier[-1] if earlier else None
    return {
        "unit": unit,
        "about": harness.description,
        "parts": parts_of(rule, harness) if rule["status"] != "cannot_test" else None,
        "cases": shown_cases(db, rule, harness),
        "first": first,
        "first_beats": beats(db, first["id"]) if first else "",
        "beats": beats(db, rule["id"]),
        "first_cases": shown_cases(db, first, harness) if first else [],
        "first_target": label_of(first["target"], harness) if first else "",
        "target": label_of(rule["target"], harness),
        "code": numbered(unit["source_text"], rule["cites"]),
        "earlier": earlier,
        "steps": db.all(
            "SELECT * FROM agent_step WHERE rule_id = ANY(%s) ORDER BY id", [[rule["id"], *(e["id"] for e in earlier)]]
        ),
    }


def beats(db, rule_id) -> str:
    """One beat for each test, in the order they ran: "x" where the old program did something else."""
    rows = db.all("SELECT verdict FROM rule_attempt WHERE rule_id = %s ORDER BY attempt_id", [rule_id])
    return "".join("." if row["verdict"] == "match" else "x" for row in rows)


def label_of(target: str, harness) -> str:
    observed = harness.observe.get(target)
    return observed.label if observed else "the error number"


def shown_cases(db, rule: dict, harness) -> list[dict]:
    """The failing inputs of a rule in words, simplest first."""
    cases = []
    for case in failing_cases(db, rule):
        normal = base_case(harness, case["today"])
        changed = differences(case["input"], normal)
        cases.append(
            {
                "changed": [f"{harness.variables[n].label} is {show(v)}" for n, v in changed.items()],
                "expected": show(case["expected"]),
                "actual": actual(case["outcome"], rule["target"]),
                "input": {harness.variables[n].label: show(v) for n, v in case["input"].items()},
                "today": show(case["today"]),
            }
        )
    return cases


def numbered(source: str, cites: list[dict], around: int = 3) -> list[dict]:
    """Every line, marked if it is cited and if it is close enough to show at once."""
    lines = source.splitlines()
    good = [c for c in cites if 1 <= c["start"] <= c["end"] <= len(lines)]
    return [
        {
            "number": n,
            "text": text.expandtabs(4),
            "cited": any(c["start"] <= n <= c["end"] for c in good),
            "near": any(c["start"] - around <= n <= c["end"] + around for c in good),
        }
        for n, text in enumerate(lines, 1)
    ]


def earlier_versions(db, rule: dict) -> list[dict]:
    return db.all(
        "WITH RECURSIVE older AS (SELECT * FROM rule WHERE id = %s "
        "UNION ALL SELECT r.* FROM rule r JOIN older o ON r.id = o.parent_id) "
        "SELECT * FROM older ORDER BY version DESC",
        [rule["parent_id"]],
    )


def find_decision(db, rule_id) -> dict | None:
    return db.one(
        "SELECT d.*, a.username FROM decision d JOIN app_user a ON a.id = d.decided_by WHERE d.rule_id = %s",
        [rule_id],
    )


@router.post("/rules/{rule_id}/decision", dependencies=[Depends(csrf)])
def decide(
    request: Request,
    rule_id: uuid.UUID,
    outcome: str = Form(),
    reason: str = Form("", max_length=2000),
    checked: str = Form(""),
    same: list[str] = Form([]),
    user: dict = Depends(approver),
):
    db, reason = request.app.state.db, reason.strip()
    if outcome not in ("approved", "rejected"):
        raise Problem(422, "Choose approve or reject")
    if len(reason) < 5:
        raise Problem(422, "Give a reason of at least 5 characters")
    if earlier := find_decision(db, rule_id):
        raise Problem(409, f"Already decided by {earlier['username']}")
    following = next_open(db, rule_id)  # before the decision, because it moves the rule to the end of the list
    try:
        with db.tx() as tx:
            rule = tx.execute("SELECT * FROM rule WHERE id = %s FOR UPDATE", [rule_id]).fetchone()
            if rule is None:
                raise Problem(404, "This rule does not exist")
            check_allowed(tx, rule, outcome, checked == "yes", set(same))
            record(tx, rule, outcome, reason, user)
    except UniqueViolation as error:
        raise Problem(409, "Already decided by someone else") from error
    return RedirectResponse(f"/runs/{rule['run_id']}/review?saved={outcome}{following}", 303)


def record(tx, rule: dict, outcome: str, reason: str, user: dict) -> None:
    sql = "INSERT INTO decision (rule_id, outcome, reason, decided_by) VALUES (%s, %s, %s, %s)"
    tx.execute(sql, [rule["id"], outcome, reason, user["id"]])
    tx.execute("UPDATE rule SET status = %s WHERE id = %s", [outcome, rule["id"]])
    audit(tx, user["username"], "decision", rule["run_id"], rule_id=rule["id"], outcome=outcome)


def next_open(db, rule_id) -> str:
    """The next rule to decide after this one, so that nobody is thrown back to the start of the list."""
    queue = db.all(
        f"SELECT r.id, r.status FROM rule r WHERE r.run_id = (SELECT run_id FROM rule WHERE id = %s) "  # noqa: S608
        f"AND {LATEST} ORDER BY {ORDER}",
        [rule_id],
    )
    ids = [item["id"] for item in queue if item["status"] in OPEN or item["id"] == rule_id]
    if rule_id not in ids or len(ids) < 2:
        return ""
    return f"&rule={ids[(ids.index(rule_id) + 1) % len(ids)]}"


def check_allowed(tx, rule: dict, outcome: str, ticked: bool, same: set[str]) -> None:
    """The state rules of PRD 4.4. The page shows the same rules, but only this check counts."""
    run = tx.execute("SELECT status FROM run WHERE id = %s", [rule["run_id"]]).fetchone()
    if run["status"] not in ("ready", "published"):
        raise Problem(409, CLOSED.get(run["status"], "This check has not finished, so nobody can decide yet"))
    if tx.execute("SELECT 1 FROM rule WHERE parent_id = %s", [rule["id"]]).fetchone():
        raise Problem(409, "A corrected version of this rule exists. Decide on that one")
    if rule["status"] not in {*BLOCKED, "held", "weak"}:
        raise Problem(409, "This rule was already decided")
    if outcome == "approved" and rule["status"] in BLOCKED:
        raise Problem(409, BLOCKED[rule["status"]])
    if outcome == "approved" and needs_tick(rule) and not ticked:
        raise Problem(422, f"To approve this rule, tick “{tick_text(rule)}”")
    if (
        outcome == "approved"
        and rule["claim_id"]
        and (left := [text for key, text in SAME.items() if key not in same])
    ):
        raise Problem(422, f"To approve this rule, compare it with the original and tick “{left[0]}”")

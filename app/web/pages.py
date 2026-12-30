"""Templates and the words that every page shares."""

import hashlib
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

from fastapi import Request
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

from app.web.plain import GROUPS, group_of
from app.web.trace import trace
from core.values import show

STATIC = Path(__file__).parent.parent / "static"
templates = Jinja2Templates(directory=Path(__file__).parent.parent / "templates")
STATUS_WORDS = {
    "draft": "Draft",
    "testable": "Waiting for tests",
    "held": "Passed",
    "weak": "Passed, few tests",
    "broken": "Wrong",
    "unstable": "Answers keep changing",
    "cannot_test": "Couldn't be tested",
    "approved": "Approved",
    "rejected": "Rejected",
    "stale": "Needs a new test",
    "queued": "Waiting",
    "running": "Running",
    "ready": "Ready for you",
    "published": "Published",
    "failed": "Failed",
    "cancelled": "Cancelled",
    "done": "Done",
}

VERDICT_WORDS = {
    "DISPROVED": "Disproved",
    "SUPPORTED_WITHIN_TESTED_DOMAIN": "Supported within the tested domain",
    "INSUFFICIENT_EVIDENCE": "Insufficient evidence",
    "BLOCKED_BY_ENVIRONMENT": "Blocked by the test environment",
    "REQUIRES_BUSINESS_APPROVAL": "Needs a business decision",
}


ACTIONS = {  # what the log calls it: what a person would say
    "login": "Signed in",
    "run started": "Started a check",
    "run cancelled": "Cancelled a check",
    "decision": "Decided on a rule",
    "budget stop": "Stopped at the AI spending limit",
    "publish finished": "Published to GitHub",
    "gap resolved": "Handled an unexplained result",
}


def when(moment: datetime | None) -> str:
    if moment is None:
        return ""
    local = moment.astimezone(ZoneInfo("Asia/Kolkata"))
    return f"{local.day} {local:%b %Y, %H:%M} IST"


def money(value) -> str:
    return f"${value:.4f}"


@lru_cache
def _version(name: str, changed: int) -> str:
    return hashlib.sha256((STATIC / name).read_bytes()).hexdigest()[:12]


def static(name: str) -> str:
    """The address changes when the file does, so a browser can keep each version for good."""
    return f"/static/{name}?v={_version(name, (STATIC / name).stat().st_mtime_ns)}"


templates.env.filters |= {"show": show, "when": when, "money": money}
templates.env.filters["action"] = lambda name: ACTIONS.get(name, name.capitalize())
templates.env.globals |= {
    "words": STATUS_WORDS | VERDICT_WORDS,
    "group_names": GROUPS,
    "group_of": group_of,
    "trace_of": trace,
    "static": static,
}


def page(request: Request, name: str, status: int = 200, **values) -> HTMLResponse:
    state = request.app.state
    shared = {
        "user": request.state.user,
        "csrf": request.state.session.get("csrf", ""),
        "warning": state.sandboxes.warning,
        "reference": request.state.id,
    }
    return templates.TemplateResponse(request, name, shared | values, status_code=status)


def same_for_all(request: Request, name: str, **values) -> HTMLResponse:
    """A page for visitors without anything personal on it. It is built once and then only sent."""
    built = request.app.state.built
    if name not in built:
        built[name] = page(request, name, **values).body
    return HTMLResponse(built[name])

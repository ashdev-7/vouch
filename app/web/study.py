"""The timed study: does Praman's evidence help people reject wrong rules? (PRD 23)

evals/study.json holds the items and one plan per participant code:
{"items": {"<ref>": {unit, sentence, cites, status, evidence}}, "codes": {"<code>": [["<ref>", "reading"], ...]}}
Correct answers are not in that file, so they cannot reach the page by mistake.
"""

import json
import re
import time
from functools import cache

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import RedirectResponse
from itsdangerous import BadSignature, URLSafeSerializer

from app.auth import Problem, csrf
from app.web.pages import page
from app.web.review import numbered
from core.harness import source_text, units
from core.sources import ROOT

router = APIRouter()
STUDY = ROOT / "evals" / "study.json"
LONGEST = 3600


@cache
def study() -> dict:
    return json.loads(STUDY.read_text(encoding="utf-8")) if STUDY.exists() else {"items": {}, "codes": {}}


def plan_for(code: str) -> list:
    if not re.fullmatch(r"[\w-]{6,40}", code) or code not in study()["codes"]:
        raise Problem(404, "This study link is not valid")
    return study()["codes"][code]


def signer(request: Request) -> URLSafeSerializer:
    return URLSafeSerializer(request.app.state.settings.secret_key, salt="praman-study")


@router.get("/study/{code}")
def show_item(request: Request, code: str, begin: bool = False):
    plan, db = plan_for(code), request.app.state.db
    done = {row["rule_ref"] for row in db.all("SELECT rule_ref FROM study_answer WHERE participant = %s", [code])}
    left = [(ref, arm) for ref, arm in plan if ref not in done]
    if not left or not (begin or done):
        return page(request, "study_text.html", title="Study", code=code, total=len(plan), finished=not left)
    ref, arm = left[0]
    item = study()["items"][ref]
    # The start time is signed, so the browser cannot change it.
    ticket = signer(request).dumps([code, ref, arm, time.time()])
    code_lines = numbered(source_text(units()[item["unit"]]["path"]), item["cites"])
    return page(
        request, "study.html", title="Study", code=code, item=item, arm=arm, ticket=ticket,
        place=len(plan) - len(left) + 1, total=len(plan), lines=code_lines,
    )  # fmt: skip


@router.post("/study/{code}/answer", dependencies=[Depends(csrf)])
def answer(request: Request, code: str, ticket: str = Form(), answer: str = Form()):
    plan_for(code)
    try:
        owner, ref, arm, started = signer(request).loads(ticket)
    except (BadSignature, ValueError) as error:
        raise Problem(422, "This page is out of date. Reload it") from error
    if owner != code or answer not in ("approve", "reject"):
        raise Problem(422, "Choose approve or reject")
    seconds = min(round(time.time() - started), LONGEST)
    request.app.state.db.run(
        "INSERT INTO study_answer (participant, rule_ref, arm, answer, seconds) VALUES (%s, %s, %s, %s, %s) "
        "ON CONFLICT (participant, rule_ref) DO NOTHING",
        [code, ref, arm, answer, seconds],
    )
    return RedirectResponse(f"/study/{code}", 303)

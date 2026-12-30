"""What depends on a piece of code, and which approved rules to test again after it changes."""

import secrets

from fastapi import APIRouter, Depends, Form, Request

from app.auth import Problem, csrf, current_user
from app.web.pages import page
from app.web.runs import begin, usable_units
from core.impact import affected, drawing, parts
from jobs.retest import rules_in_force

router = APIRouter()
KINDS = {"function": "Functions", "procedure": "Procedures", "view": "Views", "table": "Tables"}


def find_part(name: str) -> str:
    key = name.upper()
    if key not in parts():
        raise Problem(404, "There is no function, view or table with this name")
    return key


@router.get("/impact")
def show_impact(request: Request, part: str = "", user: dict = Depends(current_user)):
    known, rules = parts(), rules_in_force(request.app.state.db)
    shared = {
        "title": "What if code changes?",
        "groups": {
            words: sorted((p.name for p in known.values() if p.kind == kind), key=str.lower)
            for kind, words in KINDS.items()
        },
        "files": sum(len(p.files) for p in known.values()),
        "links": sum(len(p.uses) for p in known.values()),
        "unsure": [p.name for p in known.values() if p.dynamic],
    }
    if not part:
        most = sorted(((len(affected(key)) - 1, p) for key, p in known.items()), key=lambda x: (-x[0], x[1].name))
        return page(request, "impact.html", most=most[:10], out_of_date=stale(rules), **shared)
    key = find_part(part)
    reached = [known[name] for name in affected(key)]
    names = {p.name for p in reached}
    ours = [rule for rule in rules if rule["unit"] in names]
    return page(
        request,
        "impact.html",
        chosen=known[key],
        uses=sorted((known[name] for name in known[key].uses), key=lambda p: p.name.lower()),
        reached=reached[1:],
        through={p.name: [known[n].name for n in sorted(p.uses) if known[n].name in names] for p in reached},
        rules=ours,
        count={name: sum(rule["unit"] == name for rule in ours) for name in names},
        out_of_date=stale(ours),
        can_test=sorted({rule["unit"] for rule in ours} & usable_units(request)),
        key=secrets.token_hex(16),
        picture=drawing(key),
        **shared,
    )


def stale(rules: list[dict]) -> int:
    return sum(rule["status"] == "stale" for rule in rules)


@router.post("/impact", dependencies=[Depends(csrf)])
def test_again(
    request: Request,
    part: str = Form(""),
    key: str = Form(min_length=16, max_length=64),
    user: dict = Depends(current_user),
):
    """A run with the approved rules of everything that depends on this part, or without a part: with every rule
    that is out of date. No AI is used."""
    usable, chosen = usable_units(request), parts()[find_part(part)].name if part else None
    rules = [rule for rule in rules_in_force(request.app.state.db) if rule["unit"] in usable]
    if chosen:
        reached = {parts()[name].name for name in affected(chosen.upper())}
        rules = [rule for rule in rules if rule["unit"] in reached]
    else:
        rules = [rule for rule in rules if rule["status"] == "stale"]
    if not rules:
        raise Problem(409, "No approved rule here can be tested at the moment")
    names = [name for name in request.app.state.unit_ids if any(rule["unit"] == name for rule in rules)]
    # A new seed gives new random inputs. Otherwise unchanged code would only repeat saved results.
    config = {"units": names, "seed": secrets.randbelow(10**6) + 2, "retest": chosen}
    return begin(request, user, names, config, key, rules=rules)

"""Start a run from rules that another tool wrote."""

from pathlib import PurePath

from fastapi import APIRouter, Depends, Form, Request, UploadFile

from app.auth import Problem, csrf, current_user
from app.web.runs import begin, usable_units
from core.claims import MAX_BYTES, BadFile, read_claims, tidy

router = APIRouter()


@router.post("/imports", dependencies=[Depends(csrf)])
def start_import(
    request: Request,
    file: UploadFile,
    key: str = Form(min_length=16, max_length=64),
    user: dict = Depends(current_user),
):
    try:
        found = read_claims(file.file.read(MAX_BYTES + 1))
    except BadFile as error:
        raise Problem(422, str(error)) from error
    usable = usable_units(request)
    claims = [c for c in found.claims if c.unit in usable]
    skipped = found.skipped + [
        f"{c.name}: {c.unit} cannot be tested now" for c in found.claims if c.unit not in usable
    ]
    if not claims:
        raise Problem(422, f"None of these rules can be tested. {skipped[0]}")
    names = [name for name in request.app.state.unit_ids if any(c.unit == name for c in claims)]
    source = {"tool": found.tool, "file": tidy(PurePath(file.filename or "rules").name, 100), "skipped": skipped}
    return begin(request, user, names, {"units": names, "seed": 1, "source": source}, key, claims)

"""Login, logout and the two health checks."""

from fastapi import APIRouter, Depends, Form, Request
from fastapi.responses import JSONResponse, RedirectResponse
from psycopg import Error
from psycopg_pool import PoolTimeout

from app.auth import COOKIE, Problem, address_of, csrf, end_session, log_in, new_session
from app.web.pages import page

router = APIRouter()


@router.get("/login")
def show_login(request: Request):
    return RedirectResponse("/", 303) if request.state.user else page(request, "login.html", title="Sign in")


@router.post("/login", dependencies=[Depends(csrf)])
def do_login(request: Request, username: str = Form(max_length=100), password: str = Form(max_length=200)):
    state = request.app.state
    try:
        user = log_in(state.db, username, password, address_of(request))
    except Problem as problem:
        return page(request, "login.html", problem.status, title="Sign in", message=problem.message)
    response = RedirectResponse("/", 303)
    state.sessions.write(response, new_session(user["id"]))
    request.state.session_written = True
    return response


@router.post("/logout", dependencies=[Depends(csrf)])
def log_out(request: Request):
    if request.state.user:
        end_session(request.app.state.db, request.state.session)
    response = RedirectResponse("/login", 303)
    response.delete_cookie(COOKIE)
    request.state.session_written = True
    return response


@router.api_route("/healthz", methods=["GET", "HEAD"])  # some monitors only send HEAD
def alive():
    return {"status": "ok"}


@router.get("/readyz")
def ready(request: Request):
    state = request.app.state
    try:
        database = state.db.one("SELECT 1 AS ok") is not None
    except (Error, PoolTimeout):
        database = False
    checks = {"postgresql": database, "test_database": state.sandboxes.is_awake()}
    return JSONResponse({k: "ok" if v else "unavailable" for k, v in checks.items()}, 200 if database else 503)

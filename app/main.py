"""Create the app: settings, database, worker, routes, error pages."""

import logging
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, PlainTextResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from psycopg import DataError, OperationalError
from psycopg_pool import PoolTimeout
from starlette.exceptions import HTTPException

from ai.client import AiClient
from app import config, logs
from app.auth import Problem, RateLimit, Sessions, address_of, new_session, seed_users, user_of
from app.db import Database
from app.web import home, impact, imports, login, ops, review, runs, sign, study
from app.web.pages import page
from github.api import GitHub
from jobs.replay import recorded_on
from jobs.units import sync_units
from jobs.worker import Worker
from oracle.access import NoDatabase, OracleAccess
from postgres.access import PostgresAccess

log = logging.getLogger("vouch.web")
HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; "
    "font-src 'self'; connect-src 'self'; form-action 'self'; base-uri 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Cache-Control": "no-store",
}
MAX_BODY = 2_000_000  # bytes. The largest thing anybody sends is a rules file of 1 MB
QUIET = ("/static/", "/healthz", "/readyz")
MAX_AT_ONCE = 100  # more waiting requests than this would only make everybody wait longer


def create_app(settings=None, sandboxes=None, ai_api=None, github=None, work: bool = True) -> FastAPI:
    """The arguments replace outside services in tests. work=False leaves the worker to the caller."""
    settings = settings or config.load()
    logs.set_up()
    db = Database(settings.database_url)
    sandboxes = sandboxes or test_database(settings)

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        db.open()
        seed_users(db, settings)
        app.state.unit_ids = sync_units(db)
        app.state.worker = Worker(db, AiClient(db, settings, ai_api), sandboxes, app.state.unit_ids)
        if work and settings.worker:
            app.state.worker.start()
        try:
            yield
        finally:
            app.state.worker.stop()
            db.close()

    app = FastAPI(title="Vouch", lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings, app.state.db, app.state.sandboxes = settings, db, sandboxes
    app.state.has_ai = bool(ai_api) or settings.has_ai
    app.state.sessions, app.state.limit = Sessions(settings), RateLimit()
    app.state.built, app.state.pictures, app.state.at_once = {}, {}, 0
    app.state.github = github or GitHub(settings.github_token, settings.github_repo)
    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
    for part in (login, home, runs, imports, impact, review, sign, study, ops):
        app.include_router(part.router)
    app.middleware("http")(around_request)
    for kind in (Problem, HTTPException, RequestValidationError, Exception):
        app.add_exception_handler(kind, show_error)
    return app


def test_database(settings):
    """Oracle if it is set up, otherwise PostgreSQL, otherwise only saved results."""
    if settings.oracle_dsn and settings.oracle_password:
        return OracleAccess(settings.oracle_user, settings.oracle_password, settings.oracle_dsn)
    if settings.sandbox_url:
        return PostgresAccess(settings.sandbox_url)
    return NoDatabase(recorded_on())


async def around_request(request: Request, call_next) -> Response:
    """Count the pages that are being made. Too many at once: say so now, not after half a minute."""
    state = request.app.state
    if request.url.path.startswith(QUIET):
        return await handle(request, call_next)
    if state.at_once >= MAX_AT_ONCE:
        return PlainTextResponse("Vouch is very busy. Try again in a few seconds", 503, {"Retry-After": "5"})
    state.at_once += 1
    try:
        return await handle(request, call_next)
    finally:
        state.at_once -= 1


async def handle(request: Request, call_next) -> Response:
    """Request id, session, rate limit, security headers and one log line."""
    request.state.id, start = secrets.token_hex(4), time.perf_counter()
    logs.context.set({"request_id": request.state.id})
    state, quiet = request.app.state, request.url.path.startswith(QUIET)
    request.state.session, request.state.user = {}, None
    if too_large(request):
        return _finish(await show_error(request, Problem(413, "This is too large to send")), request, start)
    if not quiet:
        request.state.session = state.sessions.read(request)
        is_new = not request.state.session
        request.state.session = request.state.session or new_session()
        try:
            request.state.user = await _load_user(state.db, request.state.session)
        except (OperationalError, PoolTimeout) as error:
            return _finish(await show_error(request, error), request, start)
        who = str(request.state.session.get("user") or address_of(request))
        polling = request.url.path.endswith("/progress")
        if not polling and not state.limit.allow(who):
            return _finish(await show_error(request, Problem(429, "Too many requests. Wait a minute")), request, start)
    try:
        response = await call_next(request)
    except Exception as error:
        response = await show_error(request, error)
    if not quiet and is_new and not getattr(request.state, "session_written", False):
        state.sessions.write(response, request.state.session)
    return _finish(response, request, start)


def too_large(request: Request) -> bool:
    """Checked before anything is read, because reading a huge form could use up the memory."""
    if request.method in ("GET", "HEAD"):
        return False
    size = request.headers.get("content-length", "")
    return not size.isdigit() or int(size) > MAX_BODY


async def _load_user(db: Database, session: dict):
    from starlette.concurrency import run_in_threadpool

    return await run_in_threadpool(user_of, db, session) if session.get("user") else None


def _finish(response: Response, request: Request, start: float) -> Response:
    for name, value in HEADERS.items():
        response.headers[name] = value
    if request.url.path.startswith("/static/"):
        known = "v" in request.query_params or request.url.path.startswith("/static/fonts/")  # see pages.static
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable" if known else "no-cache"
    if request.app.state.settings.public:
        response.headers["Strict-Transport-Security"] = "max-age=31536000"
    if not request.url.path.startswith(QUIET):
        log.info(
            "%s %s", request.method, request.url.path,
            extra={"duration_ms": round((time.perf_counter() - start) * 1000), "error_code": response.status_code},
        )  # fmt: skip
    return response


async def show_error(request: Request, error: Exception) -> Response:
    """A clear message and a reference that is also in the log."""
    status, message = 500, "Something went wrong on our side"
    if isinstance(error, Problem):
        status, message = error.status, error.message
    elif isinstance(error, RequestValidationError):
        status, message = 422, "Something in this request was missing or not valid"
        if error.errors()[0]["loc"][0] == "path":
            status, message = 404, "This page does not exist"
    elif isinstance(error, DataError):  # for example a zero byte, which PostgreSQL cannot store
        status, message = 422, "This contains characters or numbers that cannot be saved"
    elif isinstance(error, HTTPException):
        status = error.status_code
        message = {404: "This page does not exist", 405: "This address cannot be opened like this"}.get(
            status, str(error.detail)
        )
    elif isinstance(error, OperationalError | PoolTimeout):
        status, message = 503, "The database is not available. Nothing was changed. Try again in a minute"
        log.error("database unavailable")
    else:
        log.error("unexpected error", exc_info=error)
    if request.url.path in ("/healthz", "/readyz"):
        return JSONResponse({"status": "error"}, status)
    if status == 401 and request.method == "GET" and request.url.path != "/login":
        response: Response = RedirectResponse("/login", 303)
        if request.headers.get("HX-Request"):
            response = Response(status_code=204, headers={"HX-Redirect": "/login"})
        return response
    return page(request, "error.html", status=status, message=message, title="Problem")

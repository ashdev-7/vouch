"""Login, signed sessions, CSRF tokens, roles and request limits (PRD 17)."""

import hashlib
import secrets
import time
from collections import defaultdict, deque

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError
from fastapi import Depends, Form, Request
from itsdangerous import BadSignature, URLSafeTimedSerializer

from app.config import REQUESTS_PER_MINUTE, SESSION_HOURS, Settings
from app.db import Database, audit

COOKIE = "vouch_session"
MAX_FAILURES, LOCK = 5, "15 minutes"
hasher = PasswordHasher()
DUMMY = hasher.hash(secrets.token_hex(8))  # so that an unknown name takes as long as a wrong password


class Problem(Exception):
    """An error with a message for the user."""

    def __init__(self, status: int, message: str):
        super().__init__(message)
        self.status, self.message = status, message


class Sessions:
    def __init__(self, settings: Settings):
        self.signer = URLSafeTimedSerializer(settings.secret_key, salt="vouch-session")
        self.secure = settings.public

    def read(self, request: Request) -> dict:
        try:
            return self.signer.loads(request.cookies.get(COOKIE, ""), max_age=SESSION_HOURS * 3600)
        except BadSignature:
            return {}

    def write(self, response, data: dict) -> None:
        response.set_cookie(
            COOKIE, self.signer.dumps(data), max_age=SESSION_HOURS * 3600,
            httponly=True, secure=self.secure, samesite="lax",
        )  # fmt: skip


def address_of(request: Request) -> str:
    """Where a request comes from. X-Forwarded-For can be made up by the visitor, so on a host whose proxy sets a
    header of its own, that one is used."""
    trusted = request.app.state.settings.address_header
    return (request.headers.get(trusted) if trusted else None) or (request.client.host if request.client else "")


def _session_id(session: dict) -> str:
    return hashlib.sha256(session.get("csrf", "").encode()).hexdigest()


def end_session(db: Database, session: dict) -> None:
    """The cookie stops working everywhere, also a copy of it."""
    db.run("DELETE FROM ended_session WHERE ended_at < now() - make_interval(hours => %s)", [SESSION_HOURS])
    db.run("INSERT INTO ended_session (id) VALUES (%s) ON CONFLICT DO NOTHING", [_session_id(session)])


def user_of(db: Database, session: dict) -> dict | None:
    """Who is signed in with this session, or nobody if it was ended."""
    return db.one(
        "SELECT id, username, role FROM app_user WHERE id = %s "
        "AND NOT EXISTS (SELECT 1 FROM ended_session WHERE id = %s)",
        [session["user"], _session_id(session)],
    )


def new_session(user_id: int | None = None) -> dict:
    """A new token at every login, so that an old one is worthless."""
    return {"user": user_id, "csrf": secrets.token_urlsafe(24)}


def seed_users(db: Database, settings: Settings) -> None:
    """The two demo accounts. A changed password in the settings takes effect at the next start."""
    for name, password in (
        ("engineer", settings.engineer_password),
        ("approver", settings.approver_password),
    ):
        if not password:
            continue
        known = db.one("SELECT password_hash FROM app_user WHERE username = %s", [name])
        if known and _matches(known["password_hash"], password):
            continue
        db.run(
            "INSERT INTO app_user (username, password_hash, role) VALUES (%s, %s, %s) "
            "ON CONFLICT (username) DO UPDATE SET password_hash = excluded.password_hash",
            [name, hasher.hash(password), name],
        )


def _matches(stored: str, password: str) -> bool:
    try:
        return hasher.verify(stored, password)
    except (VerificationError, InvalidHashError):
        return False


def log_in(db: Database, username: str, password: str, address: str) -> dict:
    """The user row. Raises Problem for a wrong password or too many tries."""
    where = hashlib.sha256(f"{username}|{address}".encode()).hexdigest()[:16]  # no address in the log
    failures = db.one(
        "SELECT count(*) AS n FROM audit_event WHERE action = 'failed login' AND detail->>'source' = %s "
        "AND created_at > now() - %s::interval",
        [where, LOCK],
    )["n"]
    if failures >= MAX_FAILURES:
        raise Problem(429, f"Too many failed logins. Try again in {LOCK}")
    user = db.one("SELECT id, username, role, password_hash FROM app_user WHERE username = %s", [username])
    if not _matches(user["password_hash"] if user else DUMMY, password) or user is None:
        audit(db, "unknown", "failed login", source=where)
        raise Problem(401, "Wrong username or password")
    audit(db, user["username"], "login")
    return user


def current_user(request: Request) -> dict:
    user = request.state.user
    if user is None:
        raise Problem(401, "Your session has expired. Please sign in again")
    return user


def approver(user: dict = Depends(current_user)) -> dict:
    if user["role"] != "approver":
        raise Problem(403, "Only an approver can do this")
    return user


def csrf(request: Request, csrf_token: str = Form("")) -> None:
    """Every change needs the token from the page it came from."""
    expected = request.state.session.get("csrf", "")
    if not expected or not secrets.compare_digest(expected.encode(), csrf_token.encode()):
        raise Problem(403, "This page is out of date. Reload it and try again")


class RateLimit:
    """Counts requests in memory, which is enough for one process."""

    def __init__(self, limit: int = REQUESTS_PER_MINUTE):
        self.limit, self.seen = limit, defaultdict(deque)

    def allow(self, who: str) -> bool:
        now, times = time.monotonic(), self.seen[who]
        while times and times[0] < now - 60:
            times.popleft()
        if len(times) >= self.limit:
            return False
        times.append(now)
        if len(self.seen) > 5000:
            self.seen = defaultdict(deque, {k: v for k, v in self.seen.items() if v and v[-1] > now - 60})
        return True

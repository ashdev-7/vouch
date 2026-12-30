"""The app with a fake AI and a fake GitHub, and a small browser to use it."""

import re
from decimal import Decimal

import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from github.api import GitHub
from tests.conftest import FakeAi

PASSWORDS = {"engineer": "engineer-pass-1", "approver": "approver-pass-1"}


class FakeGitHub:
    """Remembers one repository. `down` makes every call fail."""

    def __init__(self):
        self.pulls, self.files, self.down, self.calls = [], {}, False, 0

    def __call__(self, request: httpx.Request) -> httpx.Response:
        import json

        self.calls += 1
        if self.down:
            return httpx.Response(503)
        path, body = request.url.path.removeprefix("/repos/me/rules"), json.loads(request.content or "null")
        if path == "/pulls" and request.method == "GET":
            return httpx.Response(200, json=self.pulls)
        if path == "/pulls":
            self.pulls.append(
                {"html_url": "https://github.com/me/rules/pull/1", "body": body["body"], "state": "open"}
            )
            return httpx.Response(201, json=self.pulls[-1])
        if path == "/git/trees":
            self.files = {e["path"]: e["content"] for e in body["tree"]}
        answers = {"": {"default_branch": "main"}, "/git/ref/heads/main": {"object": {"sha": "p"}}}
        if path not in answers and not path.startswith("/git/"):
            return httpx.Response(404)  # the real one would refuse it too
        return httpx.Response(200, json=answers.get(path, {"sha": "s", "tree": {"sha": "t"}}))


class Site:
    def __init__(self, url, sandboxes, *answers):
        settings = Settings(
            "dev",
            "s" * 40,
            url,
            engineer_password=PASSWORDS["engineer"],
            approver_password=PASSWORDS["approver"],
            budget_run=Decimal(2),  # room for two calls at once. test_ai.py tests the limits
        )
        self.hub, self.ai = FakeGitHub(), FakeAi(*answers)
        hub = GitHub("t", "me/rules", httpx.MockTransport(self.hub), sleep=lambda _: None)
        self.app = create_app(settings, sandboxes, self.ai, hub, work=False)

    @property
    def db(self):
        return self.app.state.db

    @property
    def worker(self):
        return self.app.state.worker

    def browser(self, user: str | None = None) -> "Browser":
        browser = Browser(self.app)
        if user:
            assert browser.post("/login", username=user, password=PASSWORDS[user]).status_code == 303
        return browser


class Browser:
    def __init__(self, app):
        self.http = TestClient(app, follow_redirects=False, raise_server_exceptions=False)

    def get(self, path):
        return self.http.get(path)

    def post(self, path, token=None, **form):
        if token is None:
            page = self.http.get("/login")
            page = self.http.get("/") if page.status_code == 303 else page
            token = re.search(r'name="csrf_token" value="([^"]+)"', page.text).group(1)
        return self.http.post(path, data=form | {"csrf_token": token})

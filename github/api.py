"""The few GitHub calls that publishing needs, with timeouts and careful retries (PRD 15)."""

import re
import secrets
import time

import httpx

TIMEOUT_SECONDS, TRIES, LONGEST_WAIT = 15, 3, 30
MESSAGES = {
    401: "GitHub refused the token. It may have expired",
    403: "GitHub does not allow this. Check the permissions of the token",
    404: "GitHub cannot find the rulebook repository, or the token cannot see it",
    301: "The rulebook repository has moved. Correct GITHUB_RULEBOOK_REPO",
    409: "The rulebook repository is empty. Add a README to it first",
    422: "GitHub did not accept the change",
}


class GitHubError(Exception):
    def __init__(self, message: str, status: int = 0):
        super().__init__(message)
        self.status = status


class GitHub:
    def __init__(self, token: str, repo: str, transport: httpx.BaseTransport | None = None, sleep=time.sleep):
        self.token, self.repo, self.sleep = token, repo, sleep
        self.http = httpx.Client(
            base_url="https://api.github.com",
            timeout=TIMEOUT_SECONDS,
            transport=transport,
            headers={"Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28",
                     "User-Agent": "vouch", "Authorization": f"Bearer {token}"},
        )  # fmt: skip

    def call(self, method: str, path: str, body: dict | None = None, params: dict | None = None):
        """JSON from GitHub. Retries 429, 5xx and lost connections. Never retries 401, 403 or 422."""
        if not self.token or not re.fullmatch(r"[\w.-]+/[\w.-]+", self.repo):
            raise GitHubError("Publishing is not set up. GITHUB_TOKEN or GITHUB_RULEBOOK_REPO is missing")
        for attempt in range(TRIES):
            wait = 2**attempt + secrets.SystemRandom().random()
            try:
                reply = self.http.request(method, f"/repos/{self.repo}{path}", json=body, params=params)
            except httpx.TransportError:
                reply = None
            if reply is not None and reply.is_success:
                return reply.json()
            if reply is not None and reply.status_code != 429 and reply.status_code < 500:
                status = reply.status_code
                raise GitHubError(MESSAGES.get(status, f"GitHub answered with an error ({status})"), status)
            if reply is not None and reply.headers.get("Retry-After", "").isdigit():
                wait = min(int(reply.headers["Retry-After"]), LONGEST_WAIT)
            if attempt < TRIES - 1:
                self.sleep(wait)
        raise GitHubError("GitHub did not respond")

    def find_pull(self, branch: str) -> str | None:
        owner = self.repo.split("/")[0]
        found = self.call("GET", "/pulls", params={"head": f"{owner}:{branch}", "state": "all"})
        # One that was closed without merging was refused by somebody. The rules need a new one.
        return next((pull["html_url"] for pull in found if pull["state"] == "open" or pull.get("merged_at")), None)

    def commit_files(self, branch: str, files: dict[str, str], message: str) -> str:
        """One commit on top of the default branch. Returns the name of the default branch."""
        main = self.call("GET", "")["default_branch"]
        parent = self.call("GET", f"/git/ref/heads/{main}")["object"]["sha"]
        base = self.call("GET", f"/git/commits/{parent}")["tree"]["sha"]
        entries = [{"path": p, "mode": "100644", "type": "blob", "content": text} for p, text in files.items()]
        tree = self.call("POST", "/git/trees", {"base_tree": base, "tree": entries})["sha"]
        commit = self.call("POST", "/git/commits", {"message": message, "tree": tree, "parents": [parent]})["sha"]
        try:
            self.call("POST", "/git/refs", {"ref": f"refs/heads/{branch}", "sha": commit})
        except GitHubError as error:
            if error.status != 422:
                raise
            # The branch is left over from a publish that stopped before the pull request was opened.
            self.call("PATCH", f"/git/refs/heads/{branch}", {"sha": commit, "force": True})
        return main

    def open_pull(self, branch: str, base: str, title: str, body: str) -> str:
        try:
            return self.call("POST", "/pulls", {"title": title, "head": branch, "base": base, "body": body})[
                "html_url"
            ]
        except GitHubError:
            # The answer may have been lost after GitHub had created it.
            if found := self.find_pull(branch):
                return found
            raise

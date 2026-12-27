"""Publishing against the real GitHub. Needs a repository made only for this, and a token that is limited to it:

GITHUB_TEST_REPO=me/throwaway GITHUB_TEST_TOKEN=... pytest tests/test_github_real.py
"""

import os
import uuid

import pytest

from github.api import GitHub

REPO, TOKEN = os.environ.get("GITHUB_TEST_REPO"), os.environ.get("GITHUB_TEST_TOKEN")
pytestmark = pytest.mark.skipif(not (REPO and TOKEN), reason="needs GITHUB_TEST_REPO and GITHUB_TEST_TOKEN")


def test_a_pull_request_is_opened_once_and_never_reused_after_it_was_closed():
    api, branch = GitHub(TOKEN, REPO), f"vouch/test-{uuid.uuid4().hex[:8]}"
    main = api.commit_files(branch, {f"rules/{branch[-8:]}.yaml": "rule: a test\n"}, "Test of Vouch")
    url = api.open_pull(branch, main, "Test of Vouch", "Closed by the test itself")
    try:
        assert api.find_pull(branch) == url
        assert api.open_pull(branch, main, "Again", "") == url
    finally:
        api.call("PATCH", f"/pulls/{url.rsplit('/', 1)[1]}", {"state": "closed"})
    assert api.find_pull(branch) is None

"""Retries and files, against a fake GitHub."""

import httpx
import pytest

from github.api import GitHub, GitHubError
from github.files import one_line, quote, slug


def github(answers, waits=None):
    calls = []

    def handler(request):
        calls.append(request)
        answer = answers[min(len(calls), len(answers)) - 1]
        if isinstance(answer, Exception):
            raise answer
        return answer

    transport = httpx.MockTransport(handler)
    return GitHub("t", "me/rules", transport, sleep=(waits if waits is not None else []).append), calls


@pytest.mark.parametrize("bad", [httpx.Response(500), httpx.Response(429), httpx.ConnectError("down")])
def test_temporary_failures_are_retried(bad):
    api, calls = github([bad, bad, httpx.Response(200, json={"ok": 1})])
    assert api.call("GET", "/x") == {"ok": 1} and len(calls) == 3


def test_it_gives_up_after_three_tries():
    api, calls = github([httpx.Response(503)])
    with pytest.raises(GitHubError, match="did not respond"):
        api.call("GET", "/x")
    assert len(calls) == 3


def test_retry_after_is_respected():
    waits = []
    api, _ = github([httpx.Response(429, headers={"Retry-After": "7"}), httpx.Response(200, json={})], waits)
    api.call("GET", "/x")
    assert waits == [7]


@pytest.mark.parametrize("status", [401, 403, 404, 422])
def test_refusals_are_not_retried(status):
    api, calls = github([httpx.Response(status)])
    with pytest.raises(GitHubError):
        api.call("GET", "/x")
    assert len(calls) == 1


def test_nothing_is_sent_without_a_token():
    with pytest.raises(GitHubError, match="not set up"):
        GitHub("", "").call("GET", "/x")


def test_file_details():
    assert slug("Discount: when *no* date?", "12345678-aaaa") == "discount-when-no-date-12345678"
    assert quote("a\nb\nc\nd\ne\nf\ng", [{"start": 1, "end": 7}]).count("\n") == 4
    assert one_line("hi\n# title @someone [x](y)") == r"hi \# title \@someone \[x\](y)"

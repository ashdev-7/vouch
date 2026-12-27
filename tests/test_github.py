"""Retries and files, against a fake GitHub."""

import re

import httpx
import pytest

from core.harness import harnesses
from core.judge import parse_rule
from core.language import CannotTest, parse
from core.render import sentence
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


def test_a_text_value_cannot_write_markdown():
    """The audit's SEC-2: a rule from an AI or a file wrote an image, a link, a mention and a heading."""
    harness = harnesses()["invoiceDiscount"]
    evil = "line_basis == '![p](http://evil.example) @acme/team <img src=x> www.evil.example'"
    shown = sentence(parse_rule({"when": evil, "target": "result", "expect": "0"}, harness), harness)
    text = one_line(shown)
    assert not re.search(r"(?<!\\)[\[\]<>@]", text), text
    for active in ("![", "http://", " @acme", " www."):
        assert active not in text, active
    for bad in ("a\nb", "a\x07b", "a\u2028b", "x" * 101):
        with pytest.raises(CannotTest):
            parse(f"line_basis == '{bad}'", {"line_basis"})


@pytest.mark.parametrize(
    ("pulls", "found"),
    [([("closed", None)], None), ([("open", None)], "/2"), ([("closed", "2026-12-28")], "/2"),
     ([("closed", None), ("open", None)], "/3")],
)  # fmt: skip
def test_a_closed_pull_request_is_not_reused(pulls, found):
    """The final audit, F-15: a refused pull request made the run look published."""
    answer = [
        {"html_url": f"https://github.com/me/rules/pull/{n}", "state": state, "merged_at": merged}
        for n, (state, merged) in enumerate(pulls, 2)
    ]
    api, _ = github([httpx.Response(200, json=answer)])
    url = api.find_pull("vouch/run-1")
    assert url is None if found is None else url.endswith(found)

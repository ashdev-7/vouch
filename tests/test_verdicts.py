"""The five verdicts. A verdict says what the evidence allows, and never that a rule is right."""

import psycopg
import pytest

from core.confidence import NOT_ORACLE, VERDICTS, coverage_limits, verdict_of
from core.judge import Verdict
from tests.test_app import decide, finished, rules, site  # noqa: F401 (fixtures)

D = {"amount": "0 to 1000"}
SOLID = Verdict("held", tries=300, applicable=150, varied=True, domain=D)


@pytest.mark.parametrize(
    ("verdict", "more", "value"),
    [
        (Verdict("broken", tries=5, applicable=3), {}, "DISPROVED"),
        (Verdict("broken", tries=5, applicable=3), {"translation": ["A number is missing"]}, "DISPROVED"),
        (SOLID, {}, "SUPPORTED_WITHIN_TESTED_DOMAIN"),
        (Verdict("weak", "Few inputs", 300, 4), {}, "INSUFFICIENT_EVIDENCE"),
        (Verdict("held", tries=300, applicable=60, varied=True, domain=D), {}, "INSUFFICIENT_EVIDENCE"),
        (Verdict("held", tries=300, applicable=150, varied=False, domain=D), {}, "INSUFFICIENT_EVIDENCE"),
        (
            Verdict("held", tries=300, applicable=150, varied=True, unmoved=["x"], domain=D),
            {},
            "INSUFFICIENT_EVIDENCE",
        ),
        (Verdict("held", tries=300, applicable=150, varied=True), {}, "INSUFFICIENT_EVIDENCE"),
        (SOLID, {"not_tested": ["Holidays"]}, "INSUFFICIENT_EVIDENCE"),
        (SOLID, {"not_tested": ["Holidays"], "translation": []}, "INSUFFICIENT_EVIDENCE"),
        (SOLID, {"cites_ran": False}, "INSUFFICIENT_EVIDENCE"),
        (Verdict("unstable", "Different results"), {}, "INSUFFICIENT_EVIDENCE"),
        (Verdict("cannot_test", "Not in the language"), {}, "INSUFFICIENT_EVIDENCE"),
        (Verdict("unstable", "Out of time", blocked=True), {}, "BLOCKED_BY_ENVIRONMENT"),
        (Verdict("cannot_test", "No Oracle", blocked=True), {}, "BLOCKED_BY_ENVIRONMENT"),
        (SOLID, {"translation": []}, "REQUIRES_BUSINESS_APPROVAL"),
        (SOLID, {"translation": ["A number is missing"]}, "REQUIRES_BUSINESS_APPROVAL"),
        (SOLID, {"repairs": 1}, "REQUIRES_BUSINESS_APPROVAL"),
        (SOLID, {"database": "postgres"}, "SUPPORTED_WITHIN_TESTED_DOMAIN"),
    ],
)
def test_each_verdict_has_its_reason(verdict, more, value):
    found, why = verdict_of(verdict, **{"repairs": 0, "database": "oracle"} | more)
    assert found == value and why


def test_a_verdict_from_the_port_always_says_so():
    for verdict in (SOLID, Verdict("broken"), Verdict("weak", "Few inputs", 300, 4)):
        assert NOT_ORACLE in verdict_of(verdict, 0, "postgres")[1]
        assert NOT_ORACLE not in verdict_of(verdict, 0, "oracle")[1]


def test_unmeasured_coverage_is_a_limit():
    """Nobody measures yet which lines ran. The approver has to know that."""
    assert coverage_limits(None) and not coverage_limits(True)
    assert "not measured" in " ".join(verdict_of(SOLID, 0, "oracle", cites_ran=None)[1])
    assert verdict_of(SOLID, 0, "oracle", cites_ran=False)[0] == "INSUFFICIENT_EVIDENCE"


def test_only_the_five_verdicts_exist(finished):  # noqa: F811
    site, _ = finished  # noqa: F811
    assert len(VERDICTS) == 5
    for value in VERDICTS:
        site.db.run("UPDATE rule SET verdict = %s", [value])
    for wrong in ("VERIFIED", "high", "held"):
        with pytest.raises(psycopg.errors.CheckViolation):
            site.db.run("UPDATE rule SET verdict = %s", [wrong])


def test_no_page_and_no_file_grades_confidence(finished):  # noqa: F811
    site, address = finished  # noqa: F811
    approver = site.browser("approver")
    held = next(rule for rule in rules(site).values() if rule["status"] == "held")
    page = approver.get(f"{address}/review?rule={held['id']}").text
    assert "Insufficient evidence" in page and "Confidence:" not in page
    decide(approver, held, checked="yes")
    approver.post(f"{address}/publish")
    file = next(text for name, text in site.hub.files.items() if name.startswith("rules/"))
    assert "verdict: INSUFFICIENT_EVIDENCE" in file and "confidence" not in file


def test_the_approver_confirms_that_coverage_was_not_measured(finished):  # noqa: F811
    site, address = finished  # noqa: F811
    held = next(rule for rule in rules(site).values() if rule["status"] == "held")
    assert any("lines of the code ran" in text for text in held["scope"])


@pytest.mark.parametrize("database", ["oracle", "postgres", "target"])
def test_a_timeout_prevents_support(database):
    """The second audit, SND-13: a program that hung from 1,000 up was supported, and nobody was told."""
    held = Verdict("held", applicable=164, varied=True, domain={"amount": "0 to 5"}, timeouts=12)
    name, why = verdict_of(held, 0, database, not_tested=[])
    assert name == "INSUFFICIENT_EVIDENCE" and any("12 inputs ran out of time" in reason for reason in why)


def test_every_module_behind_a_verdict_is_in_the_key():
    """The final audit, F-14: core/sources.py was forgotten, so an approval survived a change of the tried inputs."""
    import re

    from core.evidence_key import engine_files
    from core.sources import ROOT

    waiting, seen = ["judge", "blind", "confidence", "inputs"], set()
    while waiting:
        name = waiting.pop()
        if name not in seen:
            seen.add(name)
            text = (ROOT / "core" / f"{name}.py").read_text(encoding="utf-8")
            waiting += re.findall(r"(?m)^from core\.(\w+) import", text)
    assert "sources" in seen and seen <= {path.stem for path in engine_files()}

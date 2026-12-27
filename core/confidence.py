"""What the evidence allows us to say about a rule: one of five verdicts, never the model's own opinion (PRD 10.6).

No verdict says that a rule is right. The best one says that it survived inside the inputs that were tried.
"""

from core.judge import Verdict

DISPROVED = "DISPROVED"  # a counterexample was found, and it came back when repeated
SUPPORTED = "SUPPORTED_WITHIN_TESTED_DOMAIN"
INSUFFICIENT = "INSUFFICIENT_EVIDENCE"
BLOCKED = "BLOCKED_BY_ENVIRONMENT"  # the test database could not give an answer
NEEDS_APPROVAL = "REQUIRES_BUSINESS_APPROVAL"  # enough evidence, but the wording was changed on the way
VERDICTS = (DISPROVED, SUPPORTED, INSUFFICIENT, BLOCKED, NEEDS_APPROVAL)
ENOUGH_TO_SUPPORT = 100


def verdict_of(
    verdict: Verdict,
    repairs: int,
    cites_ran: bool | None = None,
    translation: list[str] | None = None,
    not_tested: list[str] | None = None,
) -> tuple[str, list[str]]:
    """(one of VERDICTS, the reasons). cites_ran is None when coverage is not available.

    translation: None for our own rules, else the doubts about turning another tool's wording into this check.
    not_tested: everything that could still make the rule wrong. One such thing is enough to refuse support.
    """
    if verdict.status == "broken":
        return DISPROVED, ["The old program gave another result, three times in a row"]
    if verdict.blocked:
        return BLOCKED, [verdict.reason]
    if verdict.status != "held":
        return INSUFFICIENT, [verdict.reason]
    missing, changed = [], list(translation or [])
    if verdict.applicable < ENOUGH_TO_SUPPORT:
        missing.append(f"Fewer than {ENOUGH_TO_SUPPORT} matching inputs")
    if not verdict.varied:
        missing.append("Not every value in the condition was varied")
    if verdict.unmoved:
        missing.append(f"Always the same while the condition was true: {', '.join(verdict.unmoved)}")
    if not_tested:
        missing.append(f"{len(not_tested)} thing{'s' if len(not_tested) > 1 else ''} that could matter not tested")
    if cites_ran is False:
        missing.append("Some cited lines never ran")
    if translation is not None:
        changed.append("An AI turned the original wording into this check. Compare the two")
    if repairs:
        changed.append(f"Repaired {repairs} time{'s' if repairs > 1 else ''} after an earlier version broke")
    why = [*changed, f"{verdict.applicable} matching inputs, no break", *missing]
    if cites_ran is None:
        why.append("It was not measured whether the cited lines ran")
    return INSUFFICIENT if missing else NEEDS_APPROVAL if changed else SUPPORTED, why

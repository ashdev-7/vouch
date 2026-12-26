"""Confidence from evidence, never from the model's own opinion (PRD 10.6)."""

from core.judge import Verdict


def confidence(
    verdict: Verdict,
    repairs: int,
    cites_ran: bool | None = None,
    translation: list[str] | None = None,
    not_tested: list[str] | None = None,
) -> tuple[str | None, list[str]]:
    """(level, reasons). Broken rules have no level. cites_ran is None when coverage is not available.

    translation: None for our own rules, else the doubts about turning another tool's wording into this check.
    not_tested: what core/blind.py says our inputs never change. Passing tests says nothing about those, so such a
    rule is never "high".
    """
    if verdict.status == "broken":
        return None, []
    if verdict.status != "held":
        return "low", [verdict.reason]
    why = [f"{verdict.applicable} matching inputs, no break"]
    if repairs:
        why.append(f"Repaired {repairs} time{'s' if repairs > 1 else ''} after an earlier version broke")
    if not verdict.varied:
        why.append("Not every value in the condition was varied")
    if verdict.unmoved:
        why.append(f"Always the same while the condition was true: {', '.join(verdict.unmoved)}")
    if not_tested:
        why.append(f"{len(not_tested)} thing{'s' if len(not_tested) > 1 else ''} that could matter not tested")
    if cites_ran is None:
        why.append("It was not measured whether the cited lines ran")
    elif not cites_ran:
        why.append("Some cited lines never ran")
    if translation:
        return "low", [*translation, *why]
    if translation is not None:
        return "medium", ["An AI turned the original wording into this check. Compare the two", *why]
    seen_enough = verdict.applicable >= 100 and verdict.varied and not verdict.unmoved
    if seen_enough and not repairs and not not_tested and cites_ran is not False:
        return "high", why
    return ("medium" if repairs <= 1 else "low"), why

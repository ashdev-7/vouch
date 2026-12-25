"""Confidence from evidence, never from the model's own opinion (PRD 10.6)."""

from core.judge import Verdict


def confidence(verdict: Verdict, repairs: int, cites_ran: bool | None = None) -> tuple[str | None, list[str]]:
    """(level, reasons). Broken rules have no level. cites_ran is None when coverage is not available."""
    if verdict.status == "broken":
        return None, []
    if verdict.status != "held":
        return "low", [verdict.reason]
    why = [f"{verdict.applicable} matching inputs, no break"]
    if repairs:
        why.append(f"Repaired {repairs} time{'s' if repairs > 1 else ''} after an earlier version broke")
    if not verdict.varied:
        why.append("Not every value in the condition was varied")
    if cites_ran is None:
        why.append("It was not measured whether the cited lines ran")
    elif not cites_ran:
        why.append("Some cited lines never ran")
    if verdict.applicable >= 100 and not repairs and verdict.varied and cites_ran is not False:
        return "high", why
    return ("medium" if repairs <= 1 else "low"), why

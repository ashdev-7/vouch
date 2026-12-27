"""Where a rule was tested, in words. "Supported" is true only inside this domain, so it is shown and published."""

from datetime import date

from core.harness import Harness

MAX_LISTED = 12


def domain_of(harness: Harness, matching: list[dict]) -> dict[str, str]:
    """For each variable, what the inputs that met the rule's condition contained."""
    if not matching:
        return {}
    return {v.label: _words([env[name] for env in matching], v) for name, v in harness.variables.items()}


def _words(values: list, variable) -> str:
    known = sorted({value for value in values if value is not None})
    empty = "empty" if len(known) < len(set(values)) else ""
    if not known:
        return "only empty"
    shown = [f"{value:f}" if variable.type == "number" else str(value) for value in known]
    if len(shown) == 1:
        text = f"only {shown[0]}"
    elif variable.type == "text" or variable.is_id:
        more = f" and {len(shown) - MAX_LISTED} more" if len(shown) > MAX_LISTED else ""
        text = ", ".join(shown[:MAX_LISTED]) + more
    else:
        text = f"{shown[0]} to {shown[-1]}"
    if isinstance(known[0], date):
        text += ", no time of day"
    return f"{text}, or {empty}" if empty else text


def missing_rows(harness: Harness, matching: list[dict]) -> list[str]:
    """A rule about schedule 102 says nothing if our tables hold only schedule 101. The program then finds nothing,
    whatever the rule claims."""
    stored = {value for rows in harness.rows.values() for row in rows for name, value in row.items() if _is_key(name)}
    found = []
    for name, variable in harness.variables.items():
        if not variable.is_id or variable.set:
            continue
        asked = {env[name] for env in matching} - {None, 0}
        if asked and not asked & stored:
            shown = ", ".join(f"{value:f}" for value in sorted(asked)[:3])
            found.append(f"No row for {variable.label} {shown} is in our tables, so only a missing row was tried")
    return found


def _is_key(name: str) -> bool:
    return name.endswith("_ID")

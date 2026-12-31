"""What the code reads but our tests never change. A rule can be wrong there and still pass every test.

The search compares words, so it can report too much. It does not notice links between rows (columns ending in _ID),
how many rows there are, or logic outside the database. A harness file adds those by hand under `not_tested`.
"""

import re
from datetime import date
from fnmatch import fnmatch

from core.deep import missing_counts, missing_days
from core.domain import coarse, missing_rows
from core.harness import Harness, catalogue, everything_called, harnesses, model, place, source_text, units
from core.judge import ParsedRule, Verdict
from core.language import evaluate, parse
from core.limits import DATE_MOVES, DATE_PARTS, only_today, untried_limits
from core.seen import seen
from core.sources import blank_comments
from core.unreached import parts, unreached

CUT_SHORT = "The second, larger round of tests ran out of time and was not finished"
WRITES = re.compile(r"(?i)\b(update|insert\s+into|delete\s+from|merge\s+into)\s+\w+")
NOT_LINKS = ("C_CURRENCY_ID", "C_CONVERSIONTYPE_ID")  # these change the result, not only which row is read
CONDITIONS = re.compile(r"(?is)\bcase\b.*?\bend\b|\bwhere\b.*?(?=\bunion\b|\Z)|\b(?:charat|decode)\s*\([^)]*\)")


def blind_spots(
    harness: Harness, matching: list[dict], clock: str | None = None, retold: dict[str, str] | None = None
) -> list[str]:
    """What could still make a rule wrong, in words. matching: the inputs that met the rule's condition.

    A limit is left out if none of these inputs meets its `matters_if`. Anything found that the harness file does
    not explain is listed too, so a forgotten gap can be ugly but never hidden.
    clock: what core/clock.py found, if a time of day was tried. retold: what core/retell.py found.
    """
    names, known = set(harness.variables), []
    for limit in harness.not_tested:
        if limit.effect == "unknown" and "time of day" in limit.covers and clock is not None:
            continue  # it was tried, so the result decides
        if limit.about in (retold or {}):
            known += [f"{limit.about}. {retold[limit.about]}"] if retold[limit.about] else []
            continue
        condition = parse(limit.matters_if, names)
        if limit.effect == "unknown" and any(evaluate(condition, seen(harness, env)) is True for env in matching):
            known.append(limit.about)
    if clock:
        known.append(f"The hour can change the answer. {clock}")
    return known + [f"Never changed in our tests: {spot}" for spot in unexplained(harness)]


def scope_of(harness: Harness) -> list[str]:
    """Which cases the rules of this unit are about at all, for example an invoice that exists."""
    return [limit.about for limit in harness.not_tested if limit.effect == "scope"]


def gaps_of(rule: ParsedRule, harness: Harness, verdict: Verdict, today: date) -> list[str]:
    """Everything that could still make this rule wrong: what our tests never change, and parts of the rule that no
    input reached. A broken rule was stopped at its first break, so its unreached parts say nothing."""
    matching, expect = verdict.matching(), rule.when if rule.inert else rule.expect
    gaps = blind_spots(harness, matching, verdict.clock, verdict.retold)
    inputs = [seen(harness, env) | {"today": today} for env in matching]
    gaps += dict.fromkeys(gap for part in parts(rule.when, expect, inputs) for gap in missing_rows(harness, part))
    if verdict.status == "held":
        limits = untried_limits(reached_source(harness.unit), harness, matching, rule.when, today)
        if not missing_days(harness, rule.when, today, matching):
            closed = [DATE_PARTS] + ([] if missing_counts(harness, rule.when, today, matching) else [DATE_MOVES])
            limits = [limit for limit in limits if limit not in closed]
        gaps += coarse(harness, matching) + limits + only_today(rule.when, expect, today)
        gaps += unreached(rule.when, expect, harness, inputs)
    if verdict.cut:
        gaps.append(CUT_SHORT)
    return gaps


def reached_source(unit: str) -> str:
    """The unit and all code that it calls. A limit in a called function is a limit of this one too."""
    return "\n".join(source_text(path) for path in everything_called(unit))


def unexplained(harness: Harness) -> list[str]:
    explained = [pattern for limit in harness.not_tested for pattern in limit.covers]
    return [spot for spot in found(harness) if not any(fnmatch(spot, pattern) for pattern in explained)]


def found(harness: Harness) -> list[str]:
    """Names like C_INVOICE.ISVALID, 'argument P_X', 'empty amount' and 'triggers'."""
    spots = []
    places = [place(v.set)[:2] for v in harness.variables.values() if v.set]
    changed = {(table, column.name) for table, column in places}
    for table, column in sorted(_read(harness)):
        if (table, column) not in changed:
            spots.append(f"{table}.{column}")
    for name, value in harness.call.args.items():
        if not (isinstance(value, str) and value.startswith("$")):
            spots.append(f"argument {name}")
    for name, variable in harness.variables.items():
        required = variable.set and place(variable.set)[1].required and not variable.arg
        if not variable.nullable and not required:
            spots.append(f"empty {name}")
    if any(variable.type == "date" for variable in harness.variables.values()):
        spots.append("time of day")
    for name, variable in harness.variables.items():
        if variable.type == "text" and not variable.codes and not set(variable.values) <= {"Y", "N"}:
            spots.append(f"other codes of {name}")
    if any(WRITES.search(blank_comments(source_text(path), strings=True)) for path in everything_called(harness.unit)):
        spots.append("triggers")
    return spots


def _read(harness: Harness) -> set[tuple[str, str]]:
    """(table, column) for each column that appears in the same file as its table."""
    views, seen = catalogue()["views"], set()
    view_files = {view["path"]: view for view in views.values()}
    for path in everything_called(harness.unit):
        text = blank_comments(source_text(path), strings=True)
        tables = set(re.findall(r"\w+", text.upper()))
        for name, view in views.items():
            if name in tables:
                tables |= set(view["tables"])
        if path in view_files:  # a view names every column, but only its conditions change a result
            text = " ".join(CONDITIONS.findall(text))
        words = set(re.findall(r"\w+", text.upper()))
        for table in tables & set(harness.tables):
            seen |= {(table, c.name) for c in model()[table] if c.name in words and _matters(c)}
    return seen


def _matters(column) -> bool:
    return not column.is_key and (not column.name.endswith("_ID") or column.name in NOT_LINKS)


def problems() -> dict[str, list[str]]:
    """For the tests: found but not explained, and explained but not found."""
    report = {}
    for name in units():
        harness, spots = harnesses()[name], found(harnesses()[name])
        covers = [pattern for limit in harness.not_tested for pattern in limit.covers]
        lines = [f"not explained: {s}" for s in unexplained(harness)]
        lines += [f"explains nothing: {c}" for c in covers if not any(fnmatch(s, c) for s in spots)]
        if lines:
            report[name] = lines
    return report

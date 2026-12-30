"""Limits written in the old code. Each one is either tried or named as not tested, and never silently missed.

We read words, not meaning. So `unread` lists every way of writing a limit that we recognise but cannot turn into a
value. A limit that is hidden in another way, for example in a table, is named by core/blind.py or not at all.
"""

import re
from datetime import date, timedelta
from decimal import Decimal, InvalidOperation
from math import prod

from lark import Tree

from core.harness import Harness, fits_column
from core.language import CannotTest, evaluate, variables
from core.sources import blank_comments

SIZES = re.compile(r"(?i)\b(?:n?varchar2?|n?char|character(?:\s+varying)?|number|numeric|decimal)\s*\(\s*\d[\d\s,]*\)")
NUMBER = re.compile(r"(?<![\w.$])(?:\d|\.\d)(?:[\w.]|(?<=[eE])[+-](?=\d))*")
PRODUCT = re.compile(r"(?<![\w.$])\d[\d_.]*(?:\s*\*\s*\d[\d_.]*)+(?![\w.])")
QUOTED = re.compile(r"'\s*(-?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?)\s*'")
ISO_DATE = re.compile(r"'(\d{4})-(\d\d)-(\d\d)[^']*'")
PLAIN_DATE = re.compile(r"'((?:19|20|21)\d\d)([01]\d)([0-3]\d)'")
MADE_DATE = re.compile(r"(?i)\bmake_date\s*\(\s*(\d{4})\s*,\s*(\d\d?)\s*,\s*(\d\d?)\s*\)")
MONTHS = "jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec"
DATE_PARTS = "The code looks at parts of a date, such as the month or the weekday. Not every such date was tried"
DATE_MOVES = "The code moves a date by a period. The day where that matters may not have been tried"
UNREAD = {  # what we recognise in the code, without comments and without the dates that we could read
    r"'[^'\n]*\d[-/. ]\d\d?[-/. ]\d[^'\n]*'|'[^'\n]*\b(?:" + MONTHS + r")[a-z]*\b[^'\n]*\d[^'\n]*'":
        "The code has a date that we cannot read, so it was not aimed at",
    r"\b(?:extract|date_part|date_trunc|make_date|make_timestamp\w*|to_timestamp|last_day|next_day|isfinite)\s*\("
    r"|\bto_char\s*\([^()]*,\s*'[^'\n]*(?:y|mon|mm|d|q|w)[^'\n]*'|\btrunc\s*\([^()]*,\s*'":
        DATE_PARTS,
    r"\binterval\b|\b(?:add_months|numtodsinterval|numtoyminterval)\s*\(":
        DATE_MOVES,
    r"\b(?:random\w*|dbms_random|setseed|gen_random_\w+|sys_guid|uuid_generate\w*)\b":
        "The code uses chance, so the same input can give different results",
    r"\b(?:power|exp|sqrt|ln|log)\s*\(|\*\*|\^":
        "The code calculates a limit that we cannot read from it",
}  # fmt: skip


def as_number(text: str) -> Decimal | None:
    try:
        value = Decimal(text)
        return value if value.is_finite() else None
    except InvalidOperation:
        return None


def as_date(parts: tuple) -> date | None:
    try:
        return date(*map(int, parts))
    except ValueError:
        return None


def constants(source: str) -> list:
    """Numbers and dates written in the code, without the comments."""
    return _read(source)[0]


def unread(source: str) -> list[str]:
    """What could be a limit but could not be read, in words."""
    return _read(source)[1]


def _read(source: str) -> tuple[list, list[str]]:
    code = blank_comments(source).replace("..", " .. ")
    dates = [as_date(m) for pattern in (ISO_DATE, PLAIN_DATE, MADE_DATE) for m in pattern.findall(code)]
    for pattern in (ISO_DATE, PLAIN_DATE, MADE_DATE):
        code = pattern.sub(" ", code)
    gaps = [words for pattern, words in UNREAD.items() if re.search(pattern, code, re.IGNORECASE)]
    if None in dates:
        gaps.append("The code has a date that does not exist")
    numbers = [as_number(text) for text in QUOTED.findall(code)]
    code = SIZES.sub(" ", blank_comments(code, strings=True))
    strange = []
    for match in NUMBER.finditer(code):
        value = as_number(match.group())
        if value is None:
            strange.append(match.group())
        else:  # after a minus we cannot tell -500 from x - 500, so both are tried
            numbers += [value, -value] if code[: match.start()].rstrip().endswith("-") else [value]
    for text in PRODUCT.findall(code):
        factors = [as_number(part.strip()) for part in text.split("*")]
        numbers += [] if None in factors else [prod(factors)]
    if strange:
        gaps.append(f"The code has numbers that we cannot read: {', '.join(dict.fromkeys(strange))}")
    return [value for value in dict.fromkeys([*numbers, *dates]) if value is not None], gaps


def untried_limits(source: str, harness: Harness, matching: list[dict], when: Tree, today: date) -> list[str]:
    """Limits that no matching input came near, for each argument alone. A limit that the rule's own condition shuts
    out is not listed: it is outside of what the rule says."""
    found, gaps = _read(source)
    sample = matching[:: max(1, len(matching) // 20)]
    missed = {}
    for name, variable in harness.variables.items():
        if variable.type not in ("number", "date") or variable.is_id:
            continue
        tried = {env[name] for env in matching} - {None}
        for limit in found:
            if isinstance(limit, date) != (variable.type == "date") or not fits_column(variable, limit):
                continue
            step = timedelta(days=1) if variable.type == "date" else variable.step
            if tried & {limit - step, limit, limit + step}:
                continue
            if any(_allows(when, env | {name: limit, "today": today}) for env in sample):
                missed.setdefault(variable.label, []).append(f"{limit}" if variable.type == "date" else f"{limit:f}")
    return gaps + [f"The code names {', '.join(v)}. Not tried for {label}" for label, v in missed.items()]


def only_today(when: Tree, expect: Tree, today: date) -> list[str]:
    """`today` is the same in every input, so a rule that names it could be true by accident."""
    named = "today" in variables(when) | variables(expect)
    return [f"This rule depends on today's date. It was tested only on {today}"] if named else []


def _allows(when: Tree, env: dict) -> bool:
    try:
        return evaluate(when, env) is True
    except (CannotTest, ArithmeticError):
        return False

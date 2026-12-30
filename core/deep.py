"""A second, larger round for a rule that survived the first one. One test takes about a millisecond, so there is no
reason to stop at 300: a rule that is about to be trusted also faces many more mixtures and every day of two years.

These tests are run and counted, but only a break is stored one by one.
"""

import re
from collections.abc import Iterator
from datetime import date, timedelta
from decimal import Decimal
from itertools import product
from zlib import crc32

from lark import Tree

from core.harness import Harness, base_case, fits_column
from core.inputs import choices, generate, meets

MORE, PATIENCE = 1500, 150
MOST, FEW = 62, 8  # the highest count tried, and how many settings take turns with it
COUNTS = re.compile(r"(?i)DAY|MONTH")
OTHER_SETTINGS = 60  # how many different inputs of the first round take turns while the date moves


def deeper(
    trees: list[Tree], harness: Harness, source: str, today: date, seed: int, matching: list[dict]
) -> Iterator[dict]:
    """Inputs that the first round did not have. matching: the inputs of that round that met the condition."""
    yield from generate(harness, trees, source, today, seed + 1, MORE, patience=PATIENCE)
    yield from every_day(harness, trees[0], today, matching)
    yield from every_count(harness, trees[0], today, matching)


def calendar(harness: Harness, name: str, today: date) -> list[date]:
    """Every day of the year of the normal date, and of the next leap year. Together they hold each weekday, each day
    of a month, each month end, 29 February and two changes of the year."""
    first = (base_case(harness, today)[name] or today).year
    leap = next(year for year in range(first + 1, first + 9) if year % 4 == 0 and (year % 100 or year % 400 == 0))
    return [
        date(year, 1, 1) + timedelta(days=n) for year, length in ((first, 366), (leap, 366)) for n in range(length)
    ]


def every_day(harness: Harness, when: Tree, today: date, matching: list[dict]) -> Iterator[dict]:
    """Move each date alone through the calendar. The other values take turns, because a weekday may matter only
    together with some flag."""
    if not matching:
        return
    settings = matching[:: max(1, len(matching) // OTHER_SETTINGS)]
    for name, variable in harness.variables.items():
        if variable.type != "date":
            continue
        for n, day in enumerate(calendar(harness, name, today)):
            if not fits_column(variable, day):
                continue
            simple = matching[0] | {name: day}
            if meets(when, harness, simple, today):
                yield simple
            turns = (settings[(n + shift) % len(settings)] | {name: day} for shift in range(len(settings)))
            other = next((env for env in turns if meets(when, harness, env, today)), None)
            if other is not None:
                yield other


def counts(harness: Harness) -> list[str]:
    """Variables that count days or months, by the name of their column or argument: NETDAYS, FIXMONTHOFFSET."""
    return [
        name
        for name, variable in harness.variables.items()
        if variable.type == "number"
        and COUNTS.search((variable.set or variable.arg or "").split("@")[0].split(".")[-1])
    ]


def combinations(harness: Harness, today: date) -> Iterator[tuple[str, str, list[date], Decimal]]:
    """(date, count, days of one month, value): each count from 0 to 62 in every month and a leap February.

    A date moved by a count can land on the last day of a month, and only then the next move is different."""
    dates = [name for name, variable in harness.variables.items() if variable.type == "date"]
    for name, count in product(dates, counts(harness)):
        days = calendar(harness, name, today)
        months = [[d for d in days if (d.year, d.month) == (days[0].year, month)] for month in range(1, 13)]
        months.append([d for d in days if d.month == 2 and d.year == days[-1].year])
        for number, month in product(range(MOST + 1), months):
            value = Decimal(number)
            if fits_column(harness.variables[count], value):
                yield name, count, [month[-1], month[0], month[len(month) // 2]], value


def every_count(harness: Harness, when: Tree, today: date, matching: list[dict]) -> Iterator[dict]:
    settings = matching[:: max(1, len(matching) // FEW)][:FEW]
    for n, (name, count, days, value) in enumerate(combinations(harness, today)):
        turns = (settings[(n + shift) % len(settings)] for shift in range(len(settings)))
        tries = (env | {name: day, count: value} for env in turns for day in days)
        found = next((env for env in tries if meets(when, harness, env, today)), None)
        if found is not None:
            yield found


def missing_counts(harness: Harness, when: Tree, today: date, matching: list[dict]) -> list[str]:
    """As missing_days, for a count together with a month."""
    missed, sample, tried = [], matching[:: max(1, len(matching) // FEW)][:FEW], set()
    for name, count in {(name, count) for name, count, _, _ in combinations(harness, today)}:
        tried |= {(name, count, e[name].year, e[name].month, e[count]) for e in matching if e[name] is not None}
    for name, count, days, value in combinations(harness, today):
        if harness.variables[count].label in missed or (name, count, days[0].year, days[0].month, value) in tried:
            continue
        if any(meets(when, harness, e | {name: day, count: value}, today) for e in sample for day in days):
            missed.append(harness.variables[count].label)
    return missed


def missing_days(harness: Harness, when: Tree, today: date, matching: list[dict]) -> list[str]:
    """Labels of the dates for which some day of the calendar was not tried, although the rule speaks about it.

    This looks at the tests that ran, not at the list of planned ones."""
    missed, sample = [], matching[:: max(1, len(matching) // 20)]
    for name, variable in harness.variables.items():
        if variable.type != "date":
            continue
        tried = {env[name] for env in matching}
        left = (day for day in calendar(harness, name, today) if day not in tried)
        if any(meets(when, harness, env | {name: day}, today) for day in left for env in sample):
            missed.append(variable.label)
    return missed


def other_value(harness: Harness, name: str, env: dict, today: date):
    """Another value for a variable that is said to change nothing: its normal one, or one of the listed ones.

    The same input always gets the same one, so that a mismatch can be repeated."""
    normal = base_case(harness, today)[name]
    if env[name] != normal:
        return normal
    options = [value for value in choices(harness, "", today)[name] if value != normal]
    return options[crc32(repr(list(env.values())).encode()) % len(options)] if options else normal

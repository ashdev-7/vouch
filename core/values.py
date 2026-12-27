"""Values as JSON with explicit types, so that 20.00 stays 20.00 (PRD 13)."""

import hashlib
import json
from datetime import date, datetime, time
from decimal import Decimal


def tidy(value, padded: bool = False):
    """One Python type per kind of value, whatever the database driver returned. Midnight is a plain date. Any other
    time of day is kept, because it can matter. padded: the database filled the text up with spaces (CHAR)."""
    if isinstance(value, datetime):
        return value.date() if value.time() == time(0) else value.replace(tzinfo=None)
    if isinstance(value, bool) or not isinstance(value, int | float | Decimal):
        return ((value.rstrip(" ") if padded else value) or None) if isinstance(value, str) else value
    return Decimal(str(value))


def to_json(value) -> dict:
    if value is None:
        return {"type": "null", "value": None}
    if isinstance(value, bool):
        return {"type": "boolean", "value": value}
    if isinstance(value, Decimal):
        return {"type": "number", "value": f"{value:f}"}
    if isinstance(value, datetime):
        return {"type": "moment", "value": value.isoformat()}
    if isinstance(value, date):
        return {"type": "date", "value": value.isoformat()}
    return {"type": "text", "value": value}


def from_json(data: dict):
    if data["type"] == "number":
        return Decimal(data["value"])
    if data["type"] == "moment":
        return datetime.fromisoformat(data["value"])
    if data["type"] == "date":
        return date.fromisoformat(data["value"])
    return data["value"]


def pack(values: dict) -> dict:
    return {name: to_json(value) for name, value in values.items()}


def unpack(data: dict) -> dict:
    return {name: from_json(value) for name, value in data.items()}


def show(value) -> str:
    """For people: 'empty' for null, plain digits for numbers, 10 January 2026 for dates."""
    if value is None:
        return "empty"
    if isinstance(value, bool):
        return "true" if value else "false"
    if isinstance(value, datetime):
        return f"{value.day} {value:%B %Y, %H:%M:%S}"
    if isinstance(value, date):
        return f"{value.day} {value:%B %Y}"
    if isinstance(value, Decimal):
        return f"{value:f}"
    return f"“{value}”"


def plain(value) -> str:
    """As in the rule language, so that the agent can copy it."""
    if isinstance(value, date):
        return f"date'{value}'"
    if isinstance(value, str):
        return f"'{value}'"
    return "null" if value is None else f"{value:f}" if isinstance(value, Decimal) else str(value)


def read_text(text: str, kind: str):
    """A value that an AI chose, as text. Raises for the wrong type, and for sizes that only cause trouble."""
    value = {"number": Decimal, "date": date.fromisoformat, "text": str}[kind](text)
    sensible = {
        "number": lambda v: v.is_finite() and abs(v) < 10**9 and v == round(v, 6),
        "date": lambda v: 1950 <= v.year <= 2100,
        "text": lambda v: 0 < len(v) <= 40 and v.isprintable() and v == v.rstrip(),
    }[kind]
    if not sensible(value):
        raise ValueError(f"not a sensible {kind}")
    return value


def cache_key(content_hash: str, harness_hash: str, env: dict, today: date) -> str:
    """Numbers are normalised so that 20 and 20.00 are the same input."""

    def plain(value) -> str | None:
        return None if value is None else str(value.normalize() if isinstance(value, Decimal) else value)

    inputs = {name: plain(value) for name, value in env.items()}
    text = json.dumps([content_hash, harness_hash, inputs, today.isoformat()], sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()

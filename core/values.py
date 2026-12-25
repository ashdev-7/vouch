"""Values as JSON with explicit types, so that 20.00 stays 20.00 (PRD 13)."""

import hashlib
import json
from datetime import date, datetime
from decimal import Decimal


def tidy(value):
    """One Python type per kind of value, whatever the database driver returned."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, bool) or not isinstance(value, int | float | Decimal):
        return (value.rstrip(" ") or None) if isinstance(value, str) else value
    return Decimal(str(value))


def to_json(value) -> dict:
    if value is None:
        return {"type": "null", "value": None}
    if isinstance(value, bool):
        return {"type": "boolean", "value": value}
    if isinstance(value, Decimal):
        return {"type": "number", "value": f"{value:f}"}
    if isinstance(value, date):
        return {"type": "date", "value": value.isoformat()}
    return {"type": "text", "value": value}


def from_json(data: dict):
    if data["type"] == "number":
        return Decimal(data["value"])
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
    if isinstance(value, date):
        return f"{value.day} {value:%B %Y}"
    if isinstance(value, Decimal):
        return f"{value:f}"
    return f"“{value}”"


def cache_key(content_hash: str, harness_hash: str, env: dict, today: date) -> str:
    """Numbers are normalised so that 20 and 20.00 are the same input."""

    def plain(value) -> str | None:
        return None if value is None else str(value.normalize() if isinstance(value, Decimal) else value)

    inputs = {name: plain(value) for name, value in env.items()}
    text = json.dumps([content_hash, harness_hash, inputs, today.isoformat()], sort_keys=True)
    return hashlib.sha256(text.encode()).hexdigest()

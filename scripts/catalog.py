"""Read the catalogue: units, harness files, table model and base rows."""

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from functools import cache

import yaml

from scripts.sources import CACHE, ROOT, blank_comments, clean, statements

CATALOG = ROOT / "catalog"
RELATIVE_DAY = re.compile(r"today(?:([+-])(\d+))?")


class ExactLoader(yaml.SafeLoader):
    """Reads decimals exactly. A float would turn 0.1 into something else."""


ExactLoader.add_constructor("tag:yaml.org,2002:float", lambda ldr, node: Decimal(ldr.construct_scalar(node)))


@dataclass(frozen=True)
class Column:
    name: str
    type: str
    size: int | None
    default: str | None
    is_key: bool


@cache
def units() -> dict:
    return yaml.load((CATALOG / "units.yaml").read_text(encoding="utf-8"), ExactLoader)  # noqa: S506


@cache
def harnesses() -> dict[str, dict]:
    """All harness files, in catalogue order."""
    found = {}
    for unit in units()["units"]:
        path = CATALOG / "harness" / f"{unit['name']}.yaml"
        if path.exists():
            found[unit["name"]] = yaml.load(path.read_text(encoding="utf-8"), ExactLoader)  # noqa: S506
    return found


@cache
def model() -> dict[str, list[Column]]:
    """Every table in ADempiere's model file. This is also the allowlist for table and column names."""
    root = ET.parse(CACHE / "adempiere-model.xml").getroot()  # noqa: S314 (pinned, hash-checked file)
    tables = {}
    for table in root.iter("table"):
        tables[table.get("name")] = [
            Column(
                c.get("name"),
                c.get("type"),
                int(c.get("size")) if c.get("size") else None,
                c.get("default"),
                c.get("primaryKey") == "true",
            )
            for c in table.findall("column")
        ]
    for name, extra in units()["extra_columns"].items():
        known = {c.name for c in tables[name]}
        tables[name] += [Column(c, "ID", 10, None, False) for c in extra if c not in known]
    return tables


def key_column(table: str) -> str:
    keys = [c.name for c in model()[table] if c.is_key]
    if len(keys) != 1:
        raise ValueError(f"{table} needs exactly one primary key column, found {keys}")
    return keys[0]


def needed_tables() -> list[str]:
    """Tables used by any harness or view. Nothing else is created."""
    found = {t for h in harnesses().values() for t in h["tables"]}
    found |= {t for view in units()["views"].values() for t in view["tables"]}
    return sorted(found)


def base_rows() -> dict[str, dict]:
    """Rows of every harness by table and key. Two harnesses must not disagree about a row."""
    merged: dict[str, dict] = {}
    for name, harness in harnesses().items():
        for table, rows in harness["rows"].items():
            for row in rows:
                key = row[key_column(table)]
                if merged.setdefault(table, {}).setdefault(key, row) != row:
                    raise ValueError(f"{name}: {table} row {key} differs from another harness")
    return merged


def resolve(value, today: date):
    """Turn 'today-3' into a date. Everything else is returned unchanged."""
    if isinstance(value, str) and (match := RELATIVE_DAY.fullmatch(value)):
        sign, days = match.groups()
        return today + timedelta(days=int(f"{sign or '+'}{days or 0}"))
    return value


def object_sql(path: str) -> str:
    """The single CREATE statement in a source file, ready for a database driver.

    PL/SQL must keep its last semicolon. A view must not have one.
    """
    text, _ = clean((CACHE / path).read_bytes())
    found = [s for s in statements(text) if re.search(r"(?i)\bcreate\b", blank_comments(s, strings=True))]
    if len(found) != 1:
        raise ValueError(f"{path}: expected one CREATE statement, found {len(found)}")
    is_view = re.search(r"(?i)\bcreate\s+(or\s+replace\s+)?view\b", found[0])
    return found[0].rstrip().rstrip(";") if is_view else found[0]

"""Load and check the catalogue: units, harness files, table model and base rows."""

import hashlib
import json
import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal
from functools import cache
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, ValidationError, model_validator

from core.sources import CACHE, ROOT, blank_comments, clean, statements

CATALOG = ROOT / "catalog"
RELATIVE_DAY = re.compile(r"today(?:([+-])(\d+))?")
PLACE = re.compile(r"(\w+)\.(\w+)@(\d+)")
Kind = Literal["number", "date", "text"]


class ExactLoader(yaml.SafeLoader):
    """Reads decimals exactly. A float would turn 0.1 into something else."""


ExactLoader.add_constructor("tag:yaml.org,2002:float", lambda ldr, node: Decimal(ldr.construct_scalar(node)))


def read_yaml(path) -> Any:
    return yaml.load(path.read_text(encoding="utf-8"), ExactLoader)  # noqa: S506 (a SafeLoader)


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", populate_by_name=True, frozen=True)


class Variable(Strict):
    """Something that may change between inputs: a column value, an argument, or both."""

    label: str
    type: Kind
    base: Any
    values: list[Any]
    nullable: bool = False
    step: Decimal = Decimal(1)
    whole: bool = False  # an argument that takes whole numbers only
    set: str | None = None
    of: str | dict[str, str] | None = None  # the arguments that pick the record of this column, see core/seen.py
    arg: str | None = None
    codes: list[str] = []  # every code that the old system knows, tried as well as `values`
    low: Decimal | None = None  # nothing outside low and high is tried, and why_limits says why that is right
    high: Decimal | None = None
    why_limits: str = ""

    @property
    def is_id(self) -> bool:
        """A number that names a row. More or less of it has no meaning."""
        return self.type == "number" and (self.set or self.arg or "").split("@")[0].upper().endswith("_ID")


class Observed(Strict):
    """Something a rule can be about."""

    label: str
    type: Kind
    from_: str = Field(alias="from")
    tolerance: Decimal = Decimal(0)


class Call(Strict):
    function: str | None = None
    procedure: str | None = None
    args: dict[str, Any]
    out: dict[str, Kind] = {}


class Limit(Strict):
    """Something our tests never change.

    covers: names from core/blind.py that this sentence explains.
    effect: unknown prevents support. none cannot change a result, and `about` says why. scope says which cases
    the rules are about at all, for example an invoice that exists.
    matters_if: a condition in the rule language. The limit is left out for rules that never meet it.
    """

    about: str
    covers: list[str] = []
    effect: Literal["unknown", "none", "scope"] = "unknown"
    matters_if: str = "true"


class Harness(Strict):
    unit: str
    description: str
    reset: Literal["rollback", "restore"]
    tables: list[str]
    rows: dict[str, list[dict[str, Any]]]
    variables: dict[str, Variable]
    call: Call
    observe: dict[str, Observed]
    smoke: dict[str, Any]
    not_tested: list[Limit] = []
    notes: str = ""

    @model_validator(mode="after")
    def check(self) -> "Harness":
        if (self.call.function is None) == (self.call.procedure is None):
            raise ValueError("call needs either a function or a procedure")
        used = {v[1:] for v in self.call.args.values() if isinstance(v, str) and v.startswith("$")}
        for name, variable in self.variables.items():
            if variable.set is None and variable.arg is None:
                raise ValueError(f"{name} is neither set nor passed")
            if (variable.arg is not None) != (name in used):
                raise ValueError(f"{name}: arg and call.args disagree")
            if variable.base is None and not variable.nullable:
                raise ValueError(f"{name}: the base value is empty but nullable is not set")
            if (variable.low is not None or variable.high is not None) and not variable.why_limits:
                raise ValueError(f"{name}: low or high needs why_limits")
        if unknown := used - set(self.variables):
            raise ValueError(f"call uses unknown variables {sorted(unknown)}")
        if set(self.smoke) != set(self.observe):
            raise ValueError("smoke must give a value for every observed name")
        for spot in [v.set for v in self.variables.values() if v.set]:
            place(spot)
        for spot in [o.from_ for o in self.observe.values() if "@" in o.from_]:
            place(spot)
        return self

    @property
    def digest(self) -> str:
        return hashlib.sha256(self.model_dump_json(by_alias=True).encode()).hexdigest()


@dataclass(frozen=True)
class Column:
    name: str
    type: str
    size: int | None
    default: str | None
    is_key: bool
    required: bool = False


@cache
def catalogue() -> dict:
    return read_yaml(CATALOG / "units.yaml")


@cache
def units() -> dict[str, dict]:
    """Units by name, in build order."""
    return {unit["name"]: unit for unit in catalogue()["units"]}


@cache
def load_harnesses() -> tuple[dict[str, Harness], dict[str, str]]:
    """Good harnesses, and the reason for each bad one. A bad file stops only its own unit."""
    good, bad = {}, {}
    for name in units():
        try:
            harness = Harness.model_validate(read_yaml(CATALOG / "harness" / f"{name}.yaml"))
            if harness.unit != name:
                raise ValueError(f"the file is for {harness.unit}")
            good[name] = harness
        except (OSError, ValueError, ValidationError, yaml.YAMLError) as error:
            bad[name] = f"harness file is not valid: {str(error).splitlines()[0]}"
    return good, bad


def harnesses() -> dict[str, Harness]:
    return load_harnesses()[0]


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
                c.get("required") == "true",
            )
            for c in table.findall("column")
        ]
    for name, extra in catalogue()["extra_columns"].items():
        known = {c.name for c in tables[name]}
        tables[name] += [Column(c, "ID", 10, None, False) for c in extra if c not in known]
    return tables


def key_column(table: str) -> str:
    keys = [c.name for c in model()[table] if c.is_key]
    if len(keys) != 1:
        raise ValueError(f"{table} needs exactly one primary key column, found {keys}")
    return keys[0]


def place(text: str) -> tuple[str, Column, str, int]:
    """'TABLE.COLUMN@key' -> table, column, key column, key. Names must exist in the model file."""
    match = PLACE.fullmatch(text)
    if not match or match.group(1) not in model():
        raise ValueError(f"{text} is not a known place")
    table, name, key = match.groups()
    column = next((c for c in model()[table] if c.name == name), None)
    if column is None:
        raise ValueError(f"{table} has no column {name}")
    return table, column, key_column(table), int(key)


def fits_column(variable: Variable, value) -> bool:
    """A value the column would silently round or refuse would make a true rule look broken."""
    if value is None or (variable.whole and value != value.to_integral_value()):
        return value is None
    if (variable.low is not None and value < variable.low) or (variable.high is not None and value > variable.high):
        return False
    if variable.set is None:
        return True
    column = place(variable.set)[1]
    if isinstance(value, Decimal) and column.size:
        return value == value.to_integral_value() and abs(value) < 10**column.size
    return not isinstance(value, str) or len(value) <= column.size


def needed_tables() -> list[str]:
    """Tables used by any harness or view. Nothing else is created."""
    found = {t for h in harnesses().values() for t in h.tables}
    found |= {t for view in catalogue()["views"].values() for t in view["tables"]}
    return sorted(found)


def base_rows() -> dict[str, dict]:
    """Rows of every harness by table and key. Two harnesses must not disagree about a row."""
    merged: dict[str, dict] = {}
    for name, harness in harnesses().items():
        for table, rows in harness.rows.items():
            for row in rows:
                key = row[key_column(table)]
                if merged.setdefault(table, {}).setdefault(key, row) != row:
                    raise ValueError(f"{name}: {table} row {key} differs from another harness")
    return merged


def resolve(value, today: date):
    """Turn 'today-3' into a date and whole numbers into decimals."""
    if isinstance(value, str) and (match := RELATIVE_DAY.fullmatch(value)):
        sign, days = match.groups()
        return today + timedelta(days=int(f"{sign or '+'}{days or 0}"))
    if isinstance(value, int) and not isinstance(value, bool):
        return Decimal(value)
    return value


def base_case(harness: Harness, today: date) -> dict:
    return {name: resolve(v.base, today) for name, v in harness.variables.items()}


def source_text(path: str) -> str:
    return clean((CACHE / path).read_bytes())[0]


def object_sql(path: str) -> str:
    """The single CREATE statement in a source file, ready for a database driver.

    PL/SQL must keep its last semicolon. A view must not have one."""
    text = source_text(path)
    found = [s for s in statements(text) if re.search(r"(?i)\bcreate\b", blank_comments(s, strings=True))]
    if len(found) != 1:
        raise ValueError(f"{path}: expected one CREATE statement, found {len(found)}")
    is_view = re.search(r"(?i)\bcreate\s+(or\s+replace\s+)?view\b", found[0])
    return found[0].rstrip().rstrip(";") if is_view else found[0]


def everything_called(name: str) -> list[str]:
    """Paths of the unit and of all code it reaches, itself first."""
    spec, found = catalogue(), []

    def visit(item: dict) -> None:
        if item["path"] not in found:
            found.append(item["path"])
            for kind, table in (("needs", units()), ("helpers", spec["helpers"]), ("views", spec["views"])):
                for other in item.get(kind, []):
                    visit(table[other])

    visit(units()[name])
    return found


def content_hash(name: str) -> str:
    """Changes when the unit or anything it calls changes, because either can change its results."""
    texts = [source_text(path) for path in everything_called(name)]
    texts.append((CATALOG / "shims.sql").read_text(encoding="utf-8"))
    return hashlib.sha256(json.dumps(texts).encode()).hexdigest()

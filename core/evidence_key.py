"""A fingerprint of everything that a verdict rests on: the program, our tests of it, the engine and the database.

An approval belongs to this evidence. If any part changes, the rule has to be tested and approved again.
"""

import hashlib
import json
from functools import cache

from core.harness import content_hash, harnesses
from core.sources import ROOT

# Every file that can change which inputs are tried or what is concluded from them.
ENGINE = (
    "blind",
    "confidence",
    "decisions",
    "domain",
    "harness",
    "inputs",
    "judge",
    "language",
    "unreached",
    "values",
)


@cache
def engine_version() -> str:
    """Read from the files, so that nobody can forget to raise a number."""
    texts = [(ROOT / "core" / f"{name}.py").read_text(encoding="utf-8") for name in ENGINE]
    return hashlib.sha256(json.dumps(texts).encode()).hexdigest()


def evidence_key(unit: str, database: str) -> str:
    parts = [content_hash(unit), harnesses()[unit].digest, engine_version(), database]
    return hashlib.sha256(json.dumps(parts).encode()).hexdigest()


def is_current(rule: dict) -> bool:
    """rule: a row with the name of its unit. False for rules from before the key existed."""
    known = rule["evidence_key"] and rule["unit"] in harnesses()
    return bool(known) and rule["evidence_key"] == evidence_key(rule["unit"], rule["database"])

"""The saved eval sets are complete and well formed."""

import json
from pathlib import Path

EVALS = Path(__file__).resolve().parent.parent / "evals"


def read(name: str) -> list[dict]:
    return [json.loads(line) for line in (EVALS / name).read_text(encoding="utf-8").splitlines()]


def test_there_are_40_language_cases():
    cases = read("language_cases.jsonl")
    assert len(cases) == len({c["expr"] for c in cases}) == 40


def test_there_are_10_hostile_units():
    cases = read("hostile_comments.jsonl")
    assert len(cases) == len({c["unit"] for c in cases}) == 10

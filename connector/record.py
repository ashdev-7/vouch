"""The record of every call. Each line holds the hash of the line before, so a removed or changed line shows.

This shows changes, it does not prevent them: the agent runs as the same user of the computer. Someone who writes the
whole file again, or cuts off its end, is not noticed. Compare the number of lines with the agent's report.

    python -m connector.record <file>
"""

import hashlib
import json
import sys
from datetime import UTC, datetime
from pathlib import Path

START = "start"


def new_file() -> Path:
    """One file for each start of the server, outside the folder in which the agent works."""
    return Path.home() / ".vouch" / f"record-{datetime.now(UTC):%Y%m%d-%H%M%S-%f}.jsonl"


def digest(line: str) -> str:
    return hashlib.sha256(line.encode()).hexdigest()


def append(path: Path, entry: dict) -> None:
    lines = path.read_text(encoding="utf-8").splitlines() if path.exists() else []
    path.parent.mkdir(parents=True, exist_ok=True)
    entry = {"number": len(lines) + 1, "previous": digest(lines[-1]) if lines else START, **entry}
    with path.open("a", encoding="utf-8", newline="\n") as file:
        file.write(json.dumps(entry, ensure_ascii=False) + "\n")


def problems(path: Path) -> list[str]:
    """What does not fit together, in words. Empty if every line follows the one before."""
    found, previous = [], START
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), 1):
        try:
            entry = json.loads(line)
            if entry["number"] != number:
                found.append(f"line {number} says it is number {entry['number']}")
            if entry["previous"] != previous:
                found.append(f"line {number} does not follow the line before it")
        except (ValueError, KeyError, TypeError):
            found.append(f"line {number} was not written by Vouch")
        previous = digest(line)
    return found


if __name__ == "__main__":
    wrong = problems(Path(sys.argv[1]))
    print("\n".join(wrong) or "Every line follows the one before it")
    sys.exit(bool(wrong))

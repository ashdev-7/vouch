"""Turn JMeter's raw lines into one small result: python -m load.report results.jtl people processes out.json"""

import csv
import json
import sys
from collections import Counter
from pathlib import Path


def summary(rows: list[dict]) -> dict:
    """Times in milliseconds. A page that could not be opened counts as failed, and its time counts too."""
    times = sorted(int(row["elapsed"]) for row in rows)
    failed = [row for row in rows if row["success"] != "true"]
    return {
        "pages": len(rows),
        "failed": len(failed),
        "failed_with": dict(Counter(row["responseCode"][:60] for row in failed).most_common()),
        "median_ms": times[len(times) // 2],
        "p95_ms": times[min(len(times) - 1, int(len(times) * 0.95))],
        "slowest_ms": times[-1],
    }


def report(rows: list[dict], people: int, processes: int) -> dict:
    begin, end = min(int(r["timeStamp"]) for r in rows), max(int(r["timeStamp"]) for r in rows)
    everything = {"people": people, "processes": processes} | summary(rows)
    everything["pages_per_second"] = round(len(rows) / max((end - begin) / 1000, 1), 1)
    by_page = {name: summary([r for r in rows if r["label"] == name]) for name in sorted({r["label"] for r in rows})}
    return everything | {"by_page": by_page}


def main(raw: str, people: str, processes: str, out: str) -> None:
    with Path(raw).open(encoding="utf-8", newline="") as file:
        found = report(list(csv.DictReader(file)), int(people), int(processes))
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    Path(out).write_text(json.dumps(found, indent=2) + "\n", encoding="utf-8")
    print(
        f"::notice::{people} people, {processes} process(es): {found['pages_per_second']} pages a second, "
        f"{found['failed']} of {found['pages']} failed {found['failed_with'] or ''}, median {found['median_ms']} ms, "
        f"95% within {found['p95_ms']} ms, slowest {found['slowest_ms']} ms"
    )


if __name__ == "__main__":
    main(*sys.argv[1:])

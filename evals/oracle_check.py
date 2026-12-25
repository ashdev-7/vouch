"""SPIKE: everything the go/no-go needs from Oracle that run_golden.py does not cover.

1. The 40 language cases give the same answer in Oracle (PRD 22.5).
2. 50 runs of nextidfunc, which commits, leave the tables unchanged (PRD 12.4).
3. The runner user cannot do what it should not be able to do (PRD 12.2).

Usage: python spikes/oracle_check.py   (needs ORACLE_DSN and ORACLE_PASSWORD)
"""

import json
import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from spikes.attack import base_case
from spikes.rule_language import evaluate, parse
from spikes.run_golden import connect
from spikes.runners import tidy

from core import harness as catalog
from core.sources import ROOT

MUST_FAIL = {
    "create a table": "CREATE TABLE PRAMAN_RUN.X1 (a NUMBER)",
    "drop a sandbox table": "DROP TABLE PRAMAN_OWNER.C_CURRENCY",
    "change a base copy": "DELETE FROM PRAMAN_OWNER.PB_C_CURRENCY",
    "create a job": "BEGIN DBMS_SCHEDULER.CREATE_JOB('X1', 'PLSQL_BLOCK', 'BEGIN NULL; END;'); END;",
    "open a network connection": "SELECT UTL_HTTP.REQUEST('http://example.com') FROM dual",
}


def typed(value: dict):
    kind, raw = value["type"], value["value"]
    return {"number": Decimal, "date": date.fromisoformat}[kind](raw) if kind in ("number", "date") else raw


def same(a, b) -> bool:
    if isinstance(a, bool):
        a = Decimal(int(a))
    if isinstance(b, bool):
        b = Decimal(int(b))
    if isinstance(a, Decimal) and isinstance(b, Decimal):
        return abs(a - b) < Decimal("1e-30")
    return a == b


def language(cursor) -> list[dict]:
    report = []
    for line in (ROOT / "evals" / "language_cases.jsonl").read_text(encoding="utf-8").splitlines():
        case = json.loads(line)
        ours = evaluate(parse(case["expr"], set()), {})
        cursor.execute(f"SELECT {case['oracle_sql']} FROM dual")
        oracle = tidy(cursor.fetchone()[0])
        report.append(
            {
                "id": case["id"],
                "expr": case["expr"],
                "ours": ours,
                "oracle": oracle,
                "match": same(ours, oracle),
            }
        )
    return report


def resets(runner, times: int = 50) -> int:
    """How many of the runs left every listed table as it was."""
    harness = catalog.harnesses()["nextidfunc"]
    before = runner.checksum(harness["tables"])
    good = 0
    for _ in range(times):
        outcome = runner.run(harness, base_case(harness, runner.today()))
        good += outcome.kind == "ok" and runner.checksum(harness["tables"]) == before
    return good


def refused(runner) -> dict[str, str]:
    report = {}
    for label, sql in MUST_FAIL.items():
        try:
            runner.cursor.execute(sql)
            report[label] = "ALLOWED"
        except runner.lib.Error as error:
            report[label] = f"refused: {str(error).splitlines()[0][:80]}"
    return report


def main() -> int:
    runner = connect("oracle")
    report = {"run_at": datetime.now().isoformat(timespec="seconds"), "language": language(runner.cursor)}
    report["resets_that_matched"], report["resets_tried"] = resets(runner), 50
    report["rights"] = refused(runner)
    wrong = [c for c in report["language"] if not c["match"]]
    allowed = [k for k, v in report["rights"].items() if v == "ALLOWED"]
    print(f"language: {40 - len(wrong)} of 40 match", *wrong, sep="\n  ")
    print(f"resets: {report['resets_that_matched']} of 50 matched")
    print("rights:", report["rights"])
    target = Path(__file__).parent / "results" / "oracle-check.json"
    target.write_text(json.dumps(report, indent=1, default=str) + "\n", encoding="utf-8", newline="\n")
    return int(bool(wrong) or bool(allowed) or report["resets_that_matched"] != 50)


if __name__ == "__main__":
    sys.exit(main())

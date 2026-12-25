"""SPIKE: preflight every harness, then golden inputs and golden rules (PRD 7.6 and 24).

Usage: python spikes/run_golden.py postgres | oracle
Writes spikes/results/golden-<database>.json. Exits 1 if anything differs from the PRD.
"""

import json
import os
import sys
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import catalog
from scripts.sources import CACHE, clean
from spikes.attack import Judge, base_case, exact
from spikes.runners import OracleRunner, PostgresRunner

NORMAL = "round(grand_total * discount / 100, 2)"
FIXED = "add_months(add_days(first_of_month(doc_date), fix_day - 1), month_offset"
INPUTS = [
    ("invoiceDiscount", {}, "20.00"),
    ("invoiceDiscount", {"pay_date": None}, "0.00"),
    ("invoiceDiscount", {"line_basis": "Y"}, "18.00"),
    ("paymentTermDueDate", {}, "2026-02-15"),
    ("acctBalance", {"account_sign": "C"}, "-60"),
]
RULES = [
    ("invoiceDiscount", "pay_date is null and today <= add_days(doc_date, discount_days + grace_days)", NORMAL, "broken"),
    ("paymentTermDueDate", "term_id == 9501 and due_fixed == 'Y'", f"{FIXED} + if(day_of_month(doc_date) > cutoff, 1, 0))", "broken"),
    ("paymentTermDueDate", "term_id == 9501 and due_fixed == 'Y'", f"{FIXED})", "broken"),
    ("paymentTermDueDate", "term_id == 9501 and due_fixed == 'Y'", None, "held"),
    ("acctBalance", "account_type in ('A','E')", "debit - credit", "broken"),
    ("acctBalance", "account_type in ('A','E') and account_sign in ('N','D')", "debit - credit", "held"),
    ("paymentTermDueDate", "term_id == 9501 and due_fixed == 'N'", "add_days(doc_date, net_days)", "held"),
]  # fmt: skip


def two_moves(condition: str) -> str:
    """The code moves by the offset first and by one more month after that. At month ends the order matters."""
    return f"if({condition}, add_months({FIXED}), 1), {FIXED}))"


def source_of(unit: str) -> str:
    path = next(u["path"] for u in catalog.units()["units"] if u["name"] == unit)
    return clean((CACHE / path).read_bytes())[0]


def connect(kind: str):
    if kind == "oracle":
        return OracleRunner("PRAMAN_RUN", os.environ["ORACLE_PASSWORD"], os.environ["ORACLE_DSN"])
    runner = PostgresRunner(os.environ["SPIKE_POSTGRES_URL"])
    runner.build(runner.today())
    return runner


def preflight(runner, harness: dict) -> str:
    if harness["call"].get("procedure") and runner.name == "postgres":
        return "skipped: ADempiere has no PostgreSQL version"
    base = base_case(harness, runner.today())
    before = runner.checksum(harness["tables"]) if runner.name == "oracle" else None
    outcomes = [runner.run(harness, base) for _ in range(3)]
    smoke = {k: exact(v, runner.today()) for k, v in harness["smoke"].items()}
    if outcomes[0].kind != "ok" or outcomes[0].values != smoke:
        return f"FAILED: expected {smoke}, got {outcomes[0]}"
    if not all(o.same_as(outcomes[0]) for o in outcomes):
        return "FAILED: three runs gave different results"
    if before and before != runner.checksum(harness["tables"]):
        return "FAILED: tables changed"
    return "passed"


def main(kind: str) -> int:
    runner = connect(kind)
    harnesses = catalog.harnesses()
    report = {"database": kind, "run_at": datetime.now().isoformat(timespec="seconds"), "preflight": {}}
    for name, harness in harnesses.items():
        report["preflight"][name] = preflight(runner, harness)
        print(f"{name:22} {report['preflight'][name]}")
    report["inputs"] = []
    for unit, change, expected in INPUTS:
        outcome = runner.run(harnesses[unit], base_case(harnesses[unit], runner.today()) | change)
        got = outcome.values.get("result")
        want = date.fromisoformat(expected) if expected.count("-") == 2 else Decimal(expected)
        report["inputs"].append(
            {"unit": unit, "change": change, "expected": expected, "got": got, "pass": got == want}
        )
        print(f"{'PASS' if got == want else 'DIFFERS'}  {unit} {change} -> {got}")
    report["rules"] = []
    judges = {}
    for unit, when, expect, wanted in RULES:
        expect = expect or two_moves("day_of_month(doc_date) - 1 > cutoff")
        judge = judges.setdefault(unit, Judge(runner, harnesses[unit], source_of(unit)))
        runs, start = judge.runs, time.perf_counter()
        verdict = judge.test({"when": when, "target": "result", "expect": expect})
        extra = {"database_runs": judge.runs - runs, "seconds": round(time.perf_counter() - start, 2)}
        passed = verdict["status"] == wanted
        report["rules"].append(
            {"unit": unit, "when": when, "expect": expect, "must_be": wanted, "pass": passed}
            | verdict
            | extra
        )
        print(f"{'PASS' if passed else 'DIFFERS'}  {unit}: {when}\n      {verdict} {extra}")
    target = Path(__file__).parent / "results" / f"golden-{kind}.json"
    target.parent.mkdir(exist_ok=True)
    target.write_text(json.dumps(report, indent=2, default=str) + "\n", encoding="utf-8", newline="\n")
    failed = [p for p in report["preflight"].values() if p.startswith("FAILED")]
    return int(bool(failed) or not all(r["pass"] for r in report["inputs"] + report["rules"]))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

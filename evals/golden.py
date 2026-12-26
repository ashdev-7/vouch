"""Preflight every harness, then the golden inputs and golden rules (PRD 7.6 and 24).

Usage: python evals/golden.py postgres | oracle
Writes evals/results/golden-<database>.json. Exits 1 if anything differs from the PRD.
"""

import sys
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.harness import base_case, load_harnesses
from core.values import tidy
from evals.tester import FIXED, connect, save, two_moves

NORMAL = "round(grand_total * discount / 100, 2)"
INPUTS = [
    ("invoiceDiscount", {}, "20.00"),
    ("invoiceDiscount", {"pay_date": None}, "0.00"),
    ("invoiceDiscount", {"line_basis": "Y"}, "18.00"),
    ("paymentTermDueDate", {}, "2026-02-15"),
    ("invoiceDiscount", {"schedule_valid": "Y", "schedule_id": 101}, "15"),
    ("acctBalance", {"account_sign": "C"}, "-60"),
]
RULES = [
    ("invoiceDiscount", "pay_date is null and today <= add_days(doc_date, discount_days + grace_days)", NORMAL, "broken"),
    ("invoiceDiscount", "pay_date is null", "0", "broken"),
    ("invoiceDiscount", "pay_date is null and schedule_valid == 'N'", "0", "held"),
    ("paymentTermDueDate", "term_id == 9501 and due_fixed == 'Y'", f"{FIXED} + if(day_of_month(doc_date) > cutoff, 1, 0))", "broken"),
    ("paymentTermDueDate", "term_id == 9501 and due_fixed == 'Y'", f"{FIXED})", "broken"),
    ("paymentTermDueDate", "term_id == 9501 and due_fixed == 'Y'", None, "held"),
    ("acctBalance", "account_type in ('A','E')", "debit - credit", "broken"),
    ("acctBalance", "account_type in ('A','E') and account_sign in ('N','D')", "debit - credit", "held"),
    ("paymentTermDueDate", "term_id == 9501 and due_fixed == 'N'", "add_days(doc_date, net_days)", "held"),
]  # fmt: skip


def main(kind: str) -> int:
    tester = connect(kind)
    good, bad = load_harnesses()
    checks = {name: tester.preflight(h) or "passed" for name, h in good.items()} | bad
    for name, result in checks.items():
        print(f"{name:22} {result}")
    inputs = []
    for unit, change, expected in INPUTS:
        sandbox, today = tester.sandbox(unit)
        outcome = sandbox.run(base_case(good[unit], today) | change, today)
        got = outcome.values.get("result")
        want = date.fromisoformat(expected) if expected.count("-") == 2 else tidy(Decimal(expected))
        inputs.append({"unit": unit, "change": change, "expected": expected, "got": got, "pass": got == want})
        print(f"{'PASS' if got == want else 'DIFFERS'}  {unit} {change} -> {got}")
    rules = []
    for unit, when, expect, wanted in RULES:
        expect = expect or two_moves("day_of_month(doc_date) - 1 > cutoff")
        result = tester.report({"unit": unit, "when": when, "target": "result", "expect": expect})
        passed = result["status"] == wanted
        rules.append({"must_be": wanted, "pass": passed} | result)
        print(
            f"{'PASS' if passed else 'DIFFERS'}  {unit}: {result['sentence']}\n      {wanted}, {result['applicable']} matching inputs, {result['tries']} tried"
        )
    now = datetime.now().isoformat(timespec="seconds")
    save(
        f"golden-{kind}",
        {"database": kind, "run_at": now, "preflight": checks, "inputs": inputs, "rules": rules},
    )
    usable = [r for r in checks.values() if r == "passed" or r.startswith("skipped")]
    return int(len(usable) != len(checks) or not all(r["pass"] for r in inputs + rules))


if __name__ == "__main__":
    sys.exit(main(sys.argv[1]))

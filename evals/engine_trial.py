"""How good is the attack engine? Rules believed true, plus automatic wrong versions of them.

This is a trial of the engine by its author, not the eval in PRD section 22. The rules below were
written by reading the code, and a wrong version can happen to mean the same thing as the original.

Usage: python evals/engine_trial.py postgres | oracle
"""

import re
import sys
import time
from collections import Counter
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals.tester import connect, save, two_moves

ON_TIME = "pay_date <= add_days(doc_date, discount_days + grace_days)"
LATE = "pay_date > add_days(doc_date, discount_days + grace_days)"
TRUE_RULES = [
    ("currencyRound", "currency_id == 9101 and std_precision is not null and costing == 'N'", "round(amount, std_precision)"),
    ("currencyRound", "currency_id == 9101 and std_precision is not null and costing == 'Y'", "round(amount, cost_precision)"),
    ("currencyRound", "currency_id is null", "amount"),
    ("currencyRound", "std_precision is null", "amount"),
    ("nextBusinessDay", "start_date is null", "null"),
    ("paymentTermDiscount", f"term_id == 9301 and next_business_day == 'N' and {ON_TIME}", "coalesce(round(amount * discount / 100, 2), 0)"),
    ("paymentTermDiscount", "pay_date is null", "0"),
    ("paymentTermDiscount", "amount is null or doc_date is null or term_id is null", "0"),
    ("paymentTermDiscount", f"term_id == 9301 and next_business_day == 'N' and {LATE} and pay_date <= add_days(doc_date, discount_days2 + grace_days)", "round(coalesce(amount, 0) * discount2 / 100, 2)"),
    ("invoiceDiscount", "pay_date is null", "0"),
    ("invoiceDiscount", f"line_basis == 'N' and {ON_TIME}", "round(grand_total * discount / 100, 2)"),
    ("invoiceDiscount", f"line_basis == 'Y' and {ON_TIME}", "round(total_lines * discount / 100, 2)"),
    ("paymentTermDueDate", "term_id == 9501 and due_fixed == 'N'", "add_days(doc_date, net_days)"),
    ("paymentTermDueDate", "term_id == 9501 and due_fixed == 'Y'", two_moves("day_of_month(doc_date) - 1 > cutoff")),
    ("acctBalance", "account_type in ('A','E') and account_sign in ('N','D')", "debit - credit"),
    ("acctBalance", "account_id == 9601 and account_sign == 'C'", "credit - debit"),
    ("acctBalance", "account_id == 9601 and account_sign == 'N' and account_type in ('L','O','R','M')", "credit - debit"),
    ("acctBalance", "account_id == 0 or account_id is null", "debit - credit"),
    ("paymentTermDueDays", "doc_date is null or term_id == 0", "0"),
    ("paymentTermDueDays", "term_id == 9901 and due_fixed == 'N' and pay_date is not null", "coalesce(days_between(doc_date, pay_date) - net_days, 0)"),
    ("currencyConvert", "amount == 0", "0"),
    ("currencyConvert", "from_currency == to_currency", "amount"),
    ("currencyConvert", "from_currency == 91101 and to_currency == 91102 and conv_date >= date'2026-01-01' and conv_date <= date'2026-12-31' and precision is not null and amount != 0", "round(amount * rate, precision)"),
    ("invoicePaid", "status1 in ('CO','CL') and status2 in ('CO','CL') and multiplier is not null", "round(coalesce(amount1 + discount1 + write_off1 + amount2, 0), 2) * multiplier"),
    ("paymentAllocated", "charge_id > 0 and pay_amount is not null", "pay_amount"),
    ("paymentAllocated", "status in ('CO','CL') and (charge_id is null or charge_id == 0)", "round(coalesce(amount1 + amount2, 0), 2)"),
    ("paymentAvailable", "charge_id > 0 and pay_amount is not null", "0"),
]  # fmt: skip


def mutants(when: str, expect: str) -> list[tuple[str, str, str]]:
    """Fixed changes from PRD 22.1, one at a time: (what was done, when, expect)."""
    found = []
    swaps = {"<=": "<", "<": "<=", ">=": ">", ">": ">=", "==": "!=", "!=": "=="}
    for part, text in (("when", when), ("expect", expect)):

        def put(label: str, new: str, part=part) -> None:
            found.append((f"{part}: {label}", new, expect) if part == "when" else (f"{part}: {label}", when, new))

        for m in re.finditer(r"<=|>=|==|!=|<|>", text):
            put(f"{m.group()} to {swaps[m.group()]}", text[: m.start()] + swaps[m.group()] + text[m.end() :])
        for m in re.finditer(r"(?<![\w'.-])\d+(?![\w'.-])", text):
            put(f"{m.group()} plus 1", text[: m.start()] + str(int(m.group()) + 1) + text[m.end() :])
        for a, b in ((" and ", " or "), (" + ", " - "), (" - ", " + ")):
            for m in re.finditer(re.escape(a), text):
                put(f"{a.strip()} to {b.strip()}", text[: m.start()] + b + text[m.end() :])
        for m in re.finditer(r"coalesce\((.+), 0\)", text):
            put("ignore empty", text[: m.start()] + "(" + m.group(1) + ")" + text[m.end() :])
    if (
        " and " in when
        and " or " not in when
        and "(" not in re.sub(r"in \(.*?\)|add_days\(.*?\)|day_of_month\(.*?\)", "", when)
    ):
        parts = when.split(" and ")
        for i in range(len(parts)):
            found.append((f"when: drop '{parts[i]}'", " and ".join(parts[:i] + parts[i + 1 :]), expect))
    return found


def main(kind: str) -> None:
    tester, start = connect(kind), time.perf_counter()
    originals, wrong = [], []
    for unit, when, expect in TRUE_RULES:
        base = {"unit": unit, "when": when, "expect": expect, "target": "result"}
        originals.append(tester.report(base))
        for label, new_when, new_expect in mutants(when, expect):
            wrong.append({"change": label} | tester.report(base | {"when": new_when, "expect": new_expect}))
    seconds = round(time.perf_counter() - start, 1)
    kept = sum(r["status"] == "held" for r in originals)
    count = Counter(r["status"] for r in wrong)
    print(f"{kept} of {len(originals)} rules believed true held")
    print(f"{len(wrong)} changed rules: {dict(count)}, {tester.runs} database runs, {seconds} s")
    tries = [r["tries"] for r in wrong if r["status"] == "broken"]
    print(f"inputs to break: median {median(tries)}, most {max(tries)}")
    for r in [r for r in originals if r["status"] != "held"] + [r for r in wrong if r["status"] != "broken"]:
        print("  ", r["status"], r["unit"], "|", r.get("change", "ORIGINAL"), "|", r["when"], "=>", r["expect"])
    summary = {"database": kind, "seconds": seconds, "believed_true": originals, "changed": wrong}
    save(f"engine-trial-{kind}", summary)


if __name__ == "__main__":
    main(sys.argv[1])

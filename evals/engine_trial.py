"""How good is the attack engine? Rules believed true, plus automatic wrong versions of them.

This is a trial of the engine by its author, not the eval in PRD section 22. The rules below were
written by reading the code, and a wrong version can happen to mean the same thing as the original.

Usage: python evals/engine_trial.py postgres | oracle          the trial, a few minutes
       python evals/engine_trial.py postgres | oracle deep     tries the changed rules that held again, with
                                                               1500 inputs, to see which ones the trial missed
"""

import json
import re
import sys
import time
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import repeat
from pathlib import Path
from statistics import median

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals.score import EVALS
from evals.tester import PROCESSES, connect, save, two_moves

ON_TIME = "pay_date <= add_days(doc_date, discount_days + grace_days)"
PLAIN = "schedule_valid == 'N' and next_business_day == 'N'"
SCHEDULE = "schedule_valid == 'Y' and schedule_id == 101 and grand_total != 0 and total_lines != 0"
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
    ("invoiceDiscount", "pay_date is null and schedule_valid == 'N'", "0"),
    ("invoiceDiscount", f"line_basis == 'N' and {PLAIN} and {ON_TIME}", "round(grand_total * discount / 100, 2)"),
    ("invoiceDiscount", f"line_basis == 'Y' and {PLAIN} and {ON_TIME}", "round(total_lines * discount / 100, 2)"),
    ("invoiceDiscount", f"{SCHEDULE} and pay_date >= schedule_date", "schedule_amount"),
    ("invoiceDiscount", f"{SCHEDULE} and pay_date is null and schedule_date <= today", "schedule_amount"),
    ("invoiceDiscount", f"{SCHEDULE} and (schedule_date is null or pay_date < schedule_date)", "0"),
    ("nextBusinessDay", "start_date != holiday and weekday(start_date) not in (6, 7)", "start_date"),
    ("nextBusinessDay", "client_id == 9299 and weekday(start_date) in (6, 7)", "add_days(start_date, 8 - weekday(start_date))"),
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
    ("currencyConvert", "from_currency == 91101 and to_currency == 91102 and conv_date >= date'2026-01-01' and conv_date <= date'2026-12-31' and precision is not null and amount != 0 and (type_id is null or type_id == 0 or type_id == 91101)", "round(amount * rate, precision)"),
    ("invoicePaid", "status1 in ('CO','CL') and status2 in ('CO','CL') and multiplier is not null and currency1 == invoice_currency and currency2 == invoice_currency", "round(coalesce(amount1 + discount1 + write_off1 + amount2, 0), 2) * multiplier"),
    ("paymentAllocated", "charge_id > 0 and pay_amount is not null", "pay_amount"),
    ("paymentAllocated", "status in ('CO','CL') and (charge_id is null or charge_id == 0) and currency == target_currency", "round(coalesce(amount1 + amount2, 0), 2)"),
    ("paymentAllocated", "(charge_id is null or charge_id == 0) and currency == 91301 and target_currency == 91300 and rate is null and amount1 != 0", "0"),
    ("paymentAvailable", "(charge_id is null or charge_id == 0) and currency == 91501 and payment_currency == 91500 and status == 'CO' and receipt == 'Y' and rate is not null and pay_amount - round(allocated * rate, 2) > 1", "round(pay_amount - round(allocated * rate, 2), 2)"),
    ("invoiceOpen", "schedule_valid == 'N' and (schedule_id is null or schedule_id == 0) and doc_type == 'ARI' and status == 'CO' and currency == 91400 and invoice_currency == 91400 and grand_total - paid_amount - discount_amount - write_off > 1", "round(grand_total - paid_amount - discount_amount - write_off, 2)"),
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


def one(kind: str, built: str, number: int) -> tuple[dict, list[dict], int]:
    """One rule and its wrong versions, in a process and on a connection of its own."""
    unit, when, expect = TRUE_RULES[number]
    tester, wrong = connect(kind, built), []
    base = {"unit": unit, "when": when, "expect": expect, "target": "result"}
    original = tester.report(base)
    for label, new_when, new_expect in mutants(when, expect):
        wrong.append({"change": label} | tester.report(base | {"when": new_when, "expect": new_expect}))
    return original, wrong, tester.runs


def main(kind: str) -> None:
    start, numbers, built = time.perf_counter(), range(len(TRUE_RULES)), connect(kind).url
    with ProcessPoolExecutor(PROCESSES) as pool:
        done = list(pool.map(one, repeat(kind), repeat(built), numbers))
    originals, wrong = [found[0] for found in done], [rule for found in done for rule in found[1]]
    seconds = round(time.perf_counter() - start, 1)
    kept = sum(r["status"] == "held" for r in originals)
    count = Counter(r["status"] for r in wrong)
    print(f"{kept} of {len(originals)} rules believed true held")
    print(f"{len(wrong)} changed rules: {dict(count)}, {sum(found[2] for found in done)} database runs, {seconds} s")
    tries = [r["tries"] for r in wrong if r["status"] == "broken"]
    print(f"inputs to break: median {median(tries)}, most {max(tries)}")
    for r in [r for r in originals if r["status"] != "held"] + [r for r in wrong if r["status"] != "broken"]:
        print("  ", r["status"], r["unit"], "|", r.get("change", "ORIGINAL"), "|", r["when"], "=>", r["expect"])
    summary = {"database": kind, "seconds": seconds, "believed_true": originals, "changed": wrong}
    save(f"engine-trial-{kind}", summary)


def deep(kind: str) -> None:
    """A changed rule that held either still means something true, or was missed. More inputs tell which."""
    path = EVALS / "results" / f"engine-trial-{kind}.json"
    trial, tester = json.loads(path.read_text(encoding="utf-8")), connect(kind)
    tester.limit = 1500
    again = []
    for rule in [r for r in trial["changed"] if r["status"] in ("held", "weak")]:
        check = {k: rule[k] for k in ("change", "unit", "when", "target", "expect")}
        again.append({"trial": rule["status"], "trial_verdict": rule["verdict"]} | tester.report(check))
    missed = [r for r in again if r["status"] == "broken"]
    print(f"{len(again)} changed rules tried again, {len(missed)} broke and were missed by the trial")
    for r in missed:
        print("  ", r["trial_verdict"], r["unit"], "|", r["change"], "|", r["when"], "=>", r["expect"], r["changed"])
    save(
        f"engine-trial-{kind}-deep", {"database": kind, "inputs": tester.limit, "missed": len(missed), "rules": again}
    )


if __name__ == "__main__":
    (deep if sys.argv[2:] == ["deep"] else main)(sys.argv[1])

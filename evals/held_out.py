"""Nineteen wrong rules, written on 27 December 2026 after the engine was changed for the audit's nine, and not used to
tune it. The engine must not learn only the nine mistakes that it was shown.

The author of the engine wrote these too, from the source code, so this is a check against overfitting and not a
measure of accuracy. If one is ever used to improve the engine, it moves out of this list and a new one is written.

There were twenty. One, about an account that does not exist, turned out to be true when the source was read again.

Usage: python evals/held_out.py postgres | oracle
"""

import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from evals.engine_trial import LATE, ON_TIME, PLAIN, SCHEDULE
from evals.tester import connect, save

NO_CHARGE = "(charge_id is null or charge_id == 0)"
OPEN = "schedule_valid == 'N' and (schedule_id is null or schedule_id == 0) and currency == 91400 and invoice_currency == 91400"
PAY = "receipt == 'Y' and currency == 91500 and payment_currency == 91500"
WRONG = [  # unit, when, expect, what is wrong
    ("currencyRound", "currency_id == 9101 and std_precision is not null and costing == 'N'", "if(amount > 100000, floor(amount), round(amount, std_precision))", "large amounts lose their cents"),
    ("currencyRound", "currency_id == 9101 and std_precision is not null and costing == 'N'", "round(amount, min(std_precision, 4))", "at most 4 decimals"),
    ("currencyRound", "currency_id == 9101 and costing == 'Y'", "round(amount, cost_precision)", "no standard precision, no rounding"),
    ("acctBalance", "account_type in ('A','E') and account_sign in ('N','D')", "max(debit - credit, -10000)", "a floor for the balance"),
    ("acctBalance", "account_id == 9601 and account_sign == 'N' and account_type != 'A'", "credit - debit", "expense accounts count as debit too"),
    ("paymentTermDueDate", "term_id == 9501 and due_fixed == 'N'", "add_days(doc_date, min(net_days, 365))", "at most a year"),
    ("paymentTermDueDate", "term_id == 9501 and due_fixed == 'N'", "if(weekday(add_days(doc_date, net_days)) == 7, add_days(doc_date, net_days + 1), add_days(doc_date, net_days))", "Sundays move to Monday"),
    ("paymentTermDueDays", "term_id == 9901 and due_fixed == 'N' and pay_date is not null and doc_date is not null", "max(days_between(doc_date, pay_date) - net_days, 0)", "never negative"),
    ("paymentTermDiscount", f"term_id == 9301 and next_business_day == 'N' and {ON_TIME} and amount > 0", "round(amount * discount / 100, 0)", "whole numbers"),
    ("paymentTermDiscount", f"term_id == 9301 and next_business_day == 'N' and {LATE}", "0", "forgets the second discount"),
    ("paymentTermDiscount", "term_id == 9301 and pay_date <= add_days(doc_date, discount_days)", "round(coalesce(amount, 0) * discount / 100, 2)", "forgets that grace days can be negative"),
    ("invoiceDiscount", f"line_basis == 'N' and {PLAIN} and {ON_TIME}", "round(min(grand_total, total_lines * 100) * discount / 100, 2)", "a cap that depends on another amount"),
    ("invoiceDiscount", f"{SCHEDULE} and pay_date >= schedule_date", "max(schedule_amount, 0)", "a negative amount counts as 0"),
    ("paymentAllocated", f"status in ('CO','CL') and {NO_CHARGE} and currency == target_currency", "round(coalesce(amount1 + discount1 + amount2, 0), 2)", "adds the discount"),
    ("paymentAllocated", "charge_id is not null and pay_amount is not null", "pay_amount", "charge 0 is no charge"),
    ("invoicePaid", "status1 in ('CO','CL') and status2 in ('DR','VO','RE') and multiplier is not null and currency1 == invoice_currency", "round(coalesce(amount1 + discount1, 0), 2) * multiplier", "forgets the write-off"),
    ("paymentAvailable", f"{NO_CHARGE} and {PAY} and status in ('CO','CL') and pay_amount > 0", "max(pay_amount - allocated, 0)", "never negative"),
    ("invoiceOpen", f"{OPEN} and doc_type == 'ARI' and status not in ('DR','VO','IP') and grand_total > 1000", "round(grand_total - paid_amount - discount_amount - write_off, 2)", "reversed allocations do not count"),
    ("currencyConvert", "from_currency == 91101 and to_currency == 91102 and conv_date is null", "null", "an empty date means today"),
]  # fmt: skip


def run(tester) -> list[dict]:
    return [
        {"wrong": why} | tester.report({"unit": unit, "when": when, "target": "result", "expect": expect})
        for unit, when, expect, why in WRONG
    ]


if __name__ == "__main__":
    found = run(connect(sys.argv[1]))
    for rule in found:
        print(rule["verdict"], "|", rule["unit"], "|", rule["wrong"], "|", rule["not_tested"][:2])
    print(Counter(rule["verdict"] for rule in found))
    save(f"held-out-{sys.argv[1]}", {"database": sys.argv[1], "rules": found})

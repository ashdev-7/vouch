"""Take the rules of the first page and all their recorded tests out of the saved run: python -m scripts.make_bets"""

import gzip
import json
from pathlib import Path

from core.harness import base_case, harnesses, source_text, units
from core.judge import differences
from core.values import from_json, show
from jobs.evidence import input_of, outcome_of
from jobs.steps import actual

RUN, OUT = Path("evals/recorded/run.json.gz"), Path("app/bets.json")
ROUNDS = [  # the rule, how we say it here, the lines of code to show (by a piece of their text), and what happened
    {
        "rule": "0b007bdf-13d3-4867-a41a-567956906d9e",
        "job": "Converts an amount into another currency",
        "says": "The converted amount is the amount times the exchange rate, rounded.",
        "lines": ["v_Rate := currencyRate", "RETURN currencyRound(p_Amount * v_Rate"],
        "why": "The rate is only valid in 2026. One day earlier, the program finds no rate and returns nothing. "
        "The line of code really does say “amount times rate”, so anyone who only reads it would agree with the AI.",
    },
    {
        "rule": "5935d6f9-a037-4349-9270-9f313f7fabdf",
        "job": "Works out how much of a payment is still free to use",
        "says": "If a payment is booked to a charge, such as a bank fee, nothing of it is left to use.",
        "lines": ["AND C_Charge_ID > 0", "IF (v_Amt IS NOT NULL) THEN", "RETURN 0;"],
        "why": "We changed the amount, the currency and the status, and the program said 0 every time. "
        "That is not proof, but nobody has to take the AI's word for it any more.",
    },
    {
        "rule": "ae65aea5-ba7e-4d23-80a2-3a671ae7d5f8",
        "job": "Works out how much of a payment is still free to use",
        "says": "What is left of a payment is the payment minus the part that was already used.",
        "lines": ["FROM\tC_Payment_v", "v_AvailableAmt := v_AvailableAmt - v_Amt;", "ROUND(NVL(v_AvailableAmt,0), 2)"],
        "why": "Twenty tests agreed. Then we tried money going out instead of coming in. The program turns the sign "
        "around, and the AI's rule knows nothing about that.",
    },
]


def recorded(run: dict, rule_id: str) -> dict:
    """What the saved run says about one rule: every test that applied to it, in the order they ran."""
    rule = next(r for r in run["rules"] if r["id"] == rule_id)
    attempts = {a["id"]: a for a in run["attempts"]}
    harness = harnesses()[rule["unit"]]
    tests, beats = [], ""
    for link in sorted((x for x in run["links"] if x["rule_id"] == rule_id), key=lambda x: x["attempt_id"]):
        attempt = attempts[link["attempt_id"]]
        env, today = input_of(attempt)
        changed = differences(env, base_case(harness, today))
        what = ", ".join(f"{harness.variables[n].label} is {show(v)}" for n, v in list(changed.items())[:2])
        said, agrees = show(from_json(link["expected"])), link["verdict"] == "match"
        did = said if agrees else actual(outcome_of(attempt), rule["target"])  # not "0.00" beside "0"
        tests.append([what or "the normal case", *("nothing" if x == "empty" else x for x in (said, did))])
        beats += "." if agrees else "x"
    return {"unit": rule["unit"], "holds": rule["status"] == "held", "beats": beats, "tests": tests}


def totals(run: dict) -> dict:
    """The AI's own rules that could be tested, and how many of them the old program contradicted."""
    first = [r for r in run["rules"] if r["parent_id"] is None and r["status"] != "cannot_test"]
    return {"tested": len(first), "wrong": sum(r["status"] == "broken" for r in first)}


def quoted(unit: str, wanted: list[str]) -> list[list]:
    lines = source_text(units()[unit]["path"]).splitlines()
    found = []
    for piece in wanted:
        start = found[-1][0] if found else 0
        found.append(
            next([n, " ".join(text.split())] for n, text in enumerate(lines, 1) if n > start and piece in text)
        )
    return found


def main() -> None:
    run = json.loads(gzip.decompress(RUN.read_bytes()))
    rounds = []
    for item in ROUNDS:
        facts = recorded(run, item["rule"])
        rounds.append(item | facts | {"lines": quoted(facts["unit"], item["lines"])})
    text = json.dumps({"rounds": rounds} | totals(run), ensure_ascii=False, indent=1)
    OUT.write_text(text + "\n", encoding="utf-8", newline="\n")
    print({r["unit"]: (r["holds"], r["beats"].count("."), r["beats"].count("x")) for r in rounds}, totals(run))


if __name__ == "__main__":
    main()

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
        "rule": "a21761ef-a1a6-4b51-aebe-fa5f0ddb5fbb",
        "job": "Works out how much of an invoice, or of one instalment, is still open",
        "says": "If a payment on the first instalment is in another currency and there is no exchange rate, "
        "nothing of it shows as open.",
        "lines": ["v_Temp := a.Amount + a.DisCountAmt", "+ currencyConvert(v_Temp", "v_TotalOpenAmt := (s.DueAmt"],
        "why": "Then we tried a payment of 0. Nothing has to be converted, so no rate is needed, "
        "and the full 100 is still open.",
    },
    {
        "rule": "510b04c5-6e3d-4126-9abb-20fe2d666037",
        "job": "Works out how much of a payment is still free to use",
        "says": "If a payment is booked to a charge, such as a bank fee, nothing of it is left to use.",
        "lines": ["AND C_Charge_ID > 0", "IF (v_Amt IS NOT NULL) THEN", "RETURN 0;"],
        "why": "We changed the amount, the currency and the status, and the program said 0 every time. "
        "That is not proof, but nobody has to take the AI's word for it any more.",
    },
    {
        "rule": "044c18a7-946e-4046-b69e-612ba64beb20",
        "job": "Works out how much of an invoice, or of one instalment, is still open",
        "says": "What is left of the first instalment is its amount minus the payments, rounded to cents "
        "and never below 0.",
        "lines": ["v_TotalOpenAmt := (s.DueAmt", "v_TotalOpenAmt BETWEEN -0.00999", "ROUND(COALESCE(v_TotalOpenAmt"],
        "why": "120 minus 119.995 leaves half a cent. The rule rounds it up to 0.01. The program throws away anything "
        "under one cent first, and says that the instalment is paid.",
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

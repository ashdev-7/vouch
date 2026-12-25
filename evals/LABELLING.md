# How to label rules

Label by reading the code. **Do not run Vouch or look at its verdicts first** (PRD 22.2). Commit
`evals/rules.jsonl` with labels before any version is scored.

| Label | Use it when |
|---|---|
| `true` | The rule holds for every input the harness allows, including empty values |
| `false` | At least one allowed input gives a different result |
| `incomplete` | It would be true with one more condition. Counts as false |

Run `python evals/label_page.py` and open the page it names. Save the file at the end, then run it again with
`--save <file>`.

1. Read the unit and the functions it calls. Read the harness: only its variables can change.
2. For each rule ask: what if a value is empty, zero, negative, exactly on the limit, or at a month end?
3. If unsure, write a query by hand, run it, and put it in `label_note`.
4. A narrower rule is still true. "Paid *before* the last day gets the discount" is true if the last day counts too.
5. The second labeller gets 30 rules without your labels. Record both. Settle differences in writing.

One line per rule: `id, unit, when, target, expect, source (natural, plugin or seeded), label, labeller, label_note`.

**Watch out:** a changed rule is not always a wrong rule. In the engine trial of 25 December, most of the changed
rules that did not break still meant something true (`evals/results/engine-trial-postgres.json`). Seeded rules need a
label by reading, like any other.

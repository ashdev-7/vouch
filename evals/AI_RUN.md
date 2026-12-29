# Two real runs: how often is an AI's rule wrong?

| Run of 30 December 2026, 14 functions | First | Second |
|---|---|---|
| Statements by the AI | 135 | 140 |
| Rules that can be tested | 76 | 84 |
| **Wrong** | **10** | **11** |
| Supported | 16 | 15 |
| Too little evidence, which does not mean right | 50 | 58 |
| Wrong rules whose correction by the AI held | not counted | 9 of 11 |
| Time, AI calls, cost at API prices | 24 min, 137, $3.97 | 21 min, 126, $3.72 |

The second run is the cleaner one: nothing in Vouch was changed during or after it. The live site shows it. In both runs the AI wrote that
a payment's receipt flag is read but never used, and both times the program proved it wrong.

## The second run

| Function | What the AI wrote | What the program does |
|---|---|---|
| paymentAvailable | An unallocated payment of 500 has 500 available | **-500** if it is not a receipt |
| paymentAvailable | 500 paid, 200 allocated: 300 available | **-700** if it is not a receipt |
| invoiceOpen | No schedule, converted payment taken off: 150 | **-450** for a credit memo |
| invoiceOpen | No schedule, nothing paid: 300 | **-300** for a credit memo |
| invoiceOpen | With a schedule that is not valid, the total: 300 | **-300** for a credit memo |
| invoiceOpen | First instalment less what was paid, never below 0: 0 | **250** for a vendor invoice |
| invoiceOpen | Second instalment, the first one is valid: 0 | **0.01**, because it rounds the payment first |
| invoiceOpen | Second instalment, the first one is not valid: 0 | **0.01**, for the same reason |
| currencyConvert | The amount times the rate: 64.72 | **Nothing**, because the date is before the rate is valid |
| currencyRate | The stored rate: 1.25 | **Nothing**, because the rate has another conversion type |
| currencyRate | For a euro-area currency, the stored rate divided by the fixed one: 0.625 | **2.5**, from the two fixed rates |

The two that differ by one cent need an amount with six decimals. They are wrong, but a business may not care.

## The first run

The whole app ran on 14 ADempiere functions, on the developer's computer, with real AI through Claude Code. Haiku 5.5
wrote the rules and Sonnet 5.6 corrected them. It took 24 minutes and 137 calls, worth $3.97 at API prices.

The AI made 135 statements. 59 of them cannot be tested, mostly remarks such as "errors are not caught". **Of the 76 that can be tested, 10
are wrong.**

| Function | What the AI wrote | What the program does |
|---|---|---|
| paymentAvailable | An unallocated payment of 500 has 500 available | **-500** if it is not a receipt |
| paymentAvailable | 500 paid, 200 allocated: 300 available | **-700** if it is not a receipt |
| invoiceOpen | Open amount is the total less what was paid: 180 | **-420** for a credit memo |
| invoiceOpen | With a schedule that is not valid, the open amount is the total: 300 | **-300** for a credit memo |
| invoiceOpen | Second instalment, nothing paid: 200 | **-200** for a credit memo |
| invoiceOpen | First instalment less what was paid, never below 0: 0 | **220** for a vendor invoice |
| invoiceOpen | Second instalment with an empty write-off: 180 | **0** |
| invoicePaid | One allocation that cannot be converted makes the whole sum 0 | **50**: an allocation of 0 is skipped, the other one counts |
| currencyConvert | The amount times the rate: 64.72 | **Nothing**, because the date is before the rate is valid |
| currencyRate | The stored rate: 1.25 | **Nothing**, because the rate has another conversion type |

About the first two the AI had even written: "The receipt flag does not change the result; it is read but never used."

## Read this with care

- Two runs are few. Each run gives other rules, and other mistakes.
- The first run showed two mistakes of Vouch. One had rejected a rule for an invoice in currency -1, which no database would store. We fixed
  them and tested the same 76 rules again, so this is not a blind test of Vouch. In the run itself 9 were rejected.
- Each wrong rule was read against its counterexample, with the help of an AI. Nobody outside the project has checked them.
- They ran on ADempiere's PostgreSQL version, not on Oracle.

Every rule and counterexample: [first run](results/ai-run-1.json), [second run](results/ai-run-2.json). To repeat the test without AI:
`python evals/ai_run.py postgres ai-run-2`.

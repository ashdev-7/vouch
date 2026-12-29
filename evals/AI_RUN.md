# One real run: how often is an AI's rule wrong?

On 30 December 2026 the whole app ran on 14 ADempiere functions, on the developer's computer, with real AI through Claude Code. Haiku 5.5
wrote the rules and Sonnet 5.6 corrected them. It took 24 minutes and 137 calls, worth $3.97 at API prices.

The AI made 135 statements. 59 of them cannot be tested, mostly remarks such as "errors are not caught". **Of the 76 that can be tested, 10
are wrong.** 16 are supported and 50 have too little evidence, which does not mean that they are right.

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

- It is one run. Another run gives other rules, and other mistakes.
- The run showed two mistakes of Vouch. One had rejected a rule for an invoice in currency -1, which no database would store. We fixed
  them and tested the same 76 rules again, so this is not a blind test of Vouch. In the run itself 9 were rejected.
- Each of the ten was read against its counterexample, with the help of an AI. Nobody outside the project has checked them.
- It ran on ADempiere's PostgreSQL version, not on Oracle.

Every rule and counterexample: [results/ai-run-1.json](results/ai-run-1.json). To repeat the test without AI: `python evals/ai_run.py postgres`.

# Four real runs: how often is an AI's rule wrong?

| 14 functions | First, 30 December | Second, 30 December | Third, 31 December | Fourth, 31 December |
|---|---|---|---|---|
| Model that wrote the rules | Haiku 5.5 | Haiku 5.5 | Sonnet 5.6 | Sonnet 5.6 |
| Statements by the AI | 135 | 140 | 175 | 178 |
| Rules that can be tested | 76 | 84 | 158 | 167 |
| **Wrong** | **10** | **11** | **12** | **16** |
| Supported | 16 | 15 | 47 | 54 |
| Too little evidence, which does not mean right | 50 | 58 | 99 | 97 |
| Wrong rules whose correction by the AI held | not counted | 9 of 11 | 2 of 12 | **16 of 16** |
| Time, AI calls, cost at API prices | 24 min, 137, $3.97 | 21 min, 126, $3.72 | 43 min, 167, $5.98 | 23 min, 111, $4.01 |

The live site shows the fourth run. The engine, the prompts and the model changed between them, so the columns do not compare models.

## The fourth run

Of the 16 wrong rules, 10 are about `invoiceOpen` and 6 about `currencyRate`. We read each against the Oracle code, and all 16 are wrong there too.

- **Two met a mistake in the old program.** `currencyRate` asks twice if the *first* currency has joined the euro, and never if the second has
  (line 107: `cf_IsEMUMember = 'Y' AND cf_IsEMUMember ='Y'`). So it gives a fixed rate of 2.5 to a currency that never joined. The AI wrote that no
  rate is found. It described what the code seems to mean.
- **Four forgot that the target currency can be in the euro area.** The program then goes through the euro and not through the
  stored rate of the two currencies.
- **Nine differ by one cent.** The program turns every open amount within 0.00999 into 0 before it rounds. This needs amounts with fractions of
  a cent, and a business may not care.
- **One forgot to round** the second instalment of a credit memo: -220.123456 and not -220.12.

**All 16 corrections held** in a new attack with other inputs. Each still says that there is too little evidence, so a person has to look closely.
One of them, about the credit memo, is hard to read, and nobody has checked whether a business would write the rule like that.

## The third run

Its rules were tested again twice later that day with a stricter engine, without AI. The first time found one more wrong rule and raised the
supported ones from 31 to 48. The second time took the support away from one rule, because one part of it had met only missing records.
Of the 12 wrong rules, 11 are about `invoiceOpen`.

- **Ten differ by one cent.** The program turns every open amount within 0.00999 into 0 before it rounds. The rules only round, so half a
  cent became 0.01. This needs amounts with fractions of a cent, and a business may not care.
- **One is a real difference.** A payment that has no exchange rate should leave nothing open. But if the payment is 0, the program needs no
  rate, and 100 is open.
- **One is about the last day of a rate**, in `currencyConvert`. Without a date the program takes the current day **and time**, so on its last day
  the rate has already ended. The rule counts that day. We could see it only because the tests ran on that day, 31 December.

**Why only 2 corrections held:** Vouch's own check refused good ones. That is fixed. Asked again, the AI corrected the 11 of `invoiceOpen`, and all 11
corrections passed the tests. They are not in this run.

Three more rules, about `paymentTermDueDays`, broke only where ADempiere's PostgreSQL version is known to differ from Oracle. Vouch says that it
cannot tell there. They are not in the 158.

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

- Four runs are few. Each run gives other rules, and other mistakes.
- The first run showed two mistakes of Vouch. One had rejected a rule for an invoice in currency -1, which no database would store. We fixed
  them and tested the same 76 rules again, so this is not a blind test of Vouch. In the run itself 9 were rejected.
- Each wrong rule was read against its counterexample, with the help of an AI. Nobody outside the project has checked them.
- They ran on ADempiere's PostgreSQL version, not on Oracle.

Every rule and counterexample: [first run](results/ai-run-1.json), [second run](results/ai-run-2.json), [third run](results/ai-run-3.json),
[fourth run](results/ai-run-4.json). To repeat the test without AI:
`python evals/ai_run.py postgres ai-run-4`.

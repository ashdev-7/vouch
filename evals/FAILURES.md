# Every miss and false alarm

From `evals/results/version-v2.json`, PostgreSQL, 29 December 2026. 40 rules, 18 labelled wrong and 22 labelled true.

**Who made the labels: an AI assistant, not a person.** The developer saved its answers before any verdict existed
(`evals/rules.jsonl`, field `labeller`). So this measures how often Vouch agrees with a careful AI that reads the code. It is not an
accuracy against human judgement. No label was changed after the scores were seen, also where we think that the label is wrong.

## Vouch said wrong, the label says true: 3

| Rule | What happened | Who is right |
|---|---|---|
| R003, R004 `currencyRound` | Vouch tried currency 999999, which does not exist, while the precision in the rule still came from currency 9101. In practice they are the same currency | **The label.** A false alarm that our test setup causes |
| R131 `invoiceOpen` | With a valid payment schedule, the view `C_INVOICE_V` adds up the instalments (100 + 200) and not the grand total of 120. The program gives 180, the rule says 0 | **Vouch.** The label followed only one half of the view |

## Labelled wrong, not broken by Vouch: 6 of the 16 that could be tested

None was called supported. In three cases the listed gap is the real reason. In the other three the rule was held back by a different
warning, so that was luck and not insight.

| Rule | Why the label says wrong | Did Vouch name that reason? |
|---|---|---|
| R007 `nextBusinessDay` | A second holiday, or a time of day | Yes, "more than one holiday" |
| R093 `currencyRate` | Several matching rates, rates of another client, no euro flag | Yes, the first and the last |
| R153 `paymentTermDueDate` | Adding a month at a month end moves the day | Yes, "moves a date by a period" |
| R176 `nextBusinessDay` | A holiday that belongs to another client | **No** |
| R127 `paymentTermDiscount` | Another payment term that exists and gives a discount | **No** |
| R022 `paymentTermDueDate` | The time of day is cut off | **No** |

## Could not be tested here: 3

R040, R043 and R073 are about `AD_Sequence_Doc`, which has no PostgreSQL version. Two of them are labelled wrong. CI scores them on Oracle.

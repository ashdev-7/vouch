# Every miss and false alarm

From `evals/results/version-v2.json` (PostgreSQL) and `evals/results/version-v2-oracle.json` ([CI run](https://github.com/ashdev-7/vouch/actions/runs/52628518853)).
50 rules, 20 labelled wrong and 30 labelled true. The scores are the same on both databases, and so is the verdict on each of the 47
rules that both can test.

**Who made the labels:** the developer of Vouch, who is not an SQL expert, before any verdict existed. An AI helped to word the notes
(`evals/rules.jsonl`). So the labels are neither independent nor an expert's. No second person has checked them yet. No label
was changed after the scores were seen, also where we think that the label is wrong.

## These are not the first scores

The first scores showed mistakes in Vouch. We fixed them and scored again, so **the scores of today are no longer blind**. New rules are
needed to show that the fixes work in general.

| | First, blind ([file](results/version-v2-first.json)) | After the fixes |
|---|---|---|
| Wrong rules called supported | 0 of 20 | 0 of 20 |
| Wrong rules disproved | 11 of 20 | 10 of 20 |
| True rules called wrong | 4 of 30 | 1 of 30 |
| True rules supported | 9 of 30 | 11 of 30 |

| What was wrong in Vouch | What it did to the scores |
|---|---|
| It asked for a currency that does not exist, and still told the rule that its precision is 2 | Three true rules were called wrong (R003, R004, R005). One wrong rule was disproved for a false reason (R014), which was luck |
| The code raises error -20100 and the driver reports 20100. Vouch took them for two errors | On Oracle, R043 was "disproved" only because of the minus sign |
| Our tables hold a holiday 9201, so Vouch thought that client 9201 exists | It did not say that only a missing record was tried (R127, R176) |
| Four units said that a time of day cannot change a result | It can, if the rule returns the date itself (R022) |

The tests for all four are in `tests/test_seen.py`.

## Vouch says wrong, the label says true: 1

R131 `invoiceOpen`. With a valid payment schedule, the view `C_INVOICE_V` adds up the instalments (100 + 200) and not the grand total of 120.
The program gives 180, the rule says 0. **Vouch is right**, and the label followed only one half of the view.

## Labelled wrong, not disproved: 10 of 20

None is called supported. For these eight, the page names the reason:

| Rule | Why the label says wrong | What Vouch tells the reader |
|---|---|---|
| R007, R008 `nextBusinessDay` | A second holiday, or a time of day | More than one holiday was not tried. Dates have no time |
| R093 `currencyRate` | Several matching rates, rates of another client, no euro flag | Several stored rates, and no euro currency, were not tried |
| R153 `paymentTermDueDate` | Adding a month at a month end moves the day | The code moves a date by a period, and that day may not have been tried |
| R176 `nextBusinessDay` | A holiday that belongs to another client | Only a missing client was tried |
| R127 `paymentTermDiscount` | Another payment term that exists and gives a discount | Only a missing payment term was tried |
| R022 `paymentTermDueDate`, R014 `paymentTermDiscount` | The time of day is cut off | Dates have no time. A rule that keeps or compares it is wrong there |

The other two are about `AD_Sequence_Doc`, which only Oracle can test. They held there with too little evidence. **The page lists gaps, but
not the reason in the label**, so the report counts them too kindly under "a gap was named":

| Rule | Why the label says wrong | What Vouch does |
|---|---|---|
| R043 | Two sequences with the same name for the same client, one of them switched off | It never tries that. The page names only "more than two sequences with the same name" |
| R073 | The next system number is empty, or the name does not exist | An empty number does not meet the rule's own condition, because `next_sys != -1` is then not true in our language. A name that does not exist is never tried, and the setup file wrongly calls that harmless for every rule |

R040, the third rule about this function, is labelled true. It also has too little evidence: no input had an empty next system number.

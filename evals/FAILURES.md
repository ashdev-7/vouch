# Every miss and false alarm

From `evals/results/version-v2.json` (PostgreSQL) and `evals/results/version-v2-oracle.json` ([CI run](https://github.com/ashdev-7/vouch/actions/runs/52946358041)).
50 rules, 22 labelled wrong and 28 labelled true. The first three rows of
the table below are the same on both databases. On Oracle 17 of 28 true rules are supported, not 16.

**Who made the labels:** the developer of Vouch, who is not an SQL expert, before any verdict existed. An AI helped to word the notes
(`evals/rules.jsonl`). So the labels are neither independent nor an expert's. No second person has checked them yet. Two
labels, R131 and R142, were corrected later, and all scores here use the corrected ones.

## These are not the first scores

The first scores showed mistakes in Vouch. We fixed them and scored again, so **the scores of today are no longer blind**. New rules are
needed to show that the fixes work in general.

| | First, blind ([file](results/version-v2-first.json)) | After the fixes | With the tests of 31 December |
|---|---|---|---|
| Wrong rules called supported | 0 of 22 | 0 of 22 | 0 of 22 |
| Wrong rules disproved | 12 of 22 | 11 of 22 | 13 of 22 |
| True rules called wrong | 3 of 28 | 0 of 28 | 0 of 28 |
| True rules supported | 9 of 28 | 11 of 28 | 16 of 28 |

| What was wrong in Vouch | What it did to the scores |
|---|---|
| It asked for a currency that does not exist, and still told the rule that its precision is 2 | Three true rules were called wrong (R003, R004, R005). One wrong rule was disproved for a false reason (R014), which was luck |
| The code raises error -20100 and the driver reports 20100. Vouch took them for two errors | On Oracle, R043 was "disproved" only because of the minus sign |
| Our tables hold a holiday 9201, so Vouch thought that client 9201 exists | It did not say that only a missing record was tried (R127, R176) |
| Four units said that a time of day cannot change a result | It can, if the rule returns the date itself (R022) |

The tests for all four are in `tests/test_seen.py`.

**The second round first made it worse.** Its first version supported two rules that are labelled wrong, R153 and R022, and neither the 317
changed rules nor the 19 held-out rules had shown it. R153 needs a day count that lands on a month end, and a "fixed day" above 31, which our
setup file did not allow although the database does. R022 gives back a date with its hour, and the program cuts the hour off. Both are now
tests in `tests/test_false_confidence.py`.

**A wrong rule was supported on Oracle, and none of our scores counted it.** On 31 December we read the two rules that Oracle supports and
PostgreSQL does not. One says that `paymentTermDueDays` is 0 if the document date is empty or the payment term is 1. Our tables have no term 1,
so the program found nothing and gave 0. With a real term 1 the rule is wrong. The check for missing records looked at all inputs together, and
the empty dates came with a term that exists. Now it looks at each part of a rule by itself (`tests/test_seen.py`). It is one of the 317
changed rules, which have no labels. The [CI run](https://github.com/ashdev-7/vouch/actions/runs/52935020254) shows it as supported, and the [next one](https://github.com/ashdev-7/vouch/actions/runs/52946358041) does not any more.

## Two corrected labels

R131 and R142 were labelled true and are wrong. The first notes are kept in `evals/rules.jsonl`.

R131 `invoiceOpen`. With a valid payment schedule, the view `C_INVOICE_V` adds up the instalments (100 + 200) and not the grand total of 120.
The program gives 180, the rule says 0. The first note followed only one half of the view.

R142 `invoiceOpen`, the same view. With instalments of 100 and 20 the program gives 0, the rule says 180. The second round found it after 965
inputs.

## Labelled wrong, not disproved: 9 of 22

None is called supported. For these seven, the page names the reason:

| Rule | Why the label says wrong | What Vouch tells the reader |
|---|---|---|
| R007, R008 `nextBusinessDay` | A second holiday, or a time of day | More than one holiday was not tried. Dates have no time |
| R093 `currencyRate` | Several matching rates, rates of another client, no euro flag | Several stored rates, and no euro currency, were not tried |
| R176 `nextBusinessDay` | A holiday that belongs to another client | Only a missing client was tried |
| R127 `paymentTermDiscount` | Another payment term that exists and gives a discount | Only a missing payment term was tried |
| R022 `paymentTermDueDate`, R014 `paymentTermDiscount` | The time of day is cut off | It shows a time of day where the rule and the program differ, or says that dates here have no time |

The other two are about `AD_Sequence_Doc`, which only Oracle can test. They held there with too little evidence. **The page lists gaps, but
not the reason in the label**, so the report counts them too kindly under "a gap was named":

| Rule | Why the label says wrong | What Vouch does |
|---|---|---|
| R043 | Two sequences with the same name for the same client, one of them switched off | It never tries that. The page names only "more than two sequences with the same name" |
| R073 | The next system number is empty, or the name does not exist | An empty number does not meet the rule's own condition, because `next_sys != -1` is then not true in our language. A name that does not exist is never tried, and the setup file wrongly calls that harmless for every rule |

R040, the third rule about this function, is labelled true. It also has too little evidence: no input had an empty next system number.

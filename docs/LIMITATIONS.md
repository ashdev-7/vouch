# Known limitations

**Oracle has run only in CI (26 December 2026),** in a throwaway container, never on a permanent server. The engine trial
gave the same result on Oracle and on ADempiere's PostgreSQL versions.

## The sandbox is not a full ADempiere

- Foreign keys, check rules, triggers and `NOT NULL` (except on keys) are left out.
- `charAt` is our own small function. ADempiere ships it as Java.
- Five columns that `C_PAYMENT_V` reads are missing from the model file. We add them empty.
- Rows are made up. What the code reads but our tests never change is listed for each unit in `catalog/harness/` under `not_tested`, and shown with every rule it can affect.

## The public site tests on PostgreSQL, not on Oracle

A live Oracle needs a credit card, which the developer does not have. The site runs ADempiere's own PostgreSQL version of
each function, names it on every run and in every pull request, and shows the Oracle source. Oracle runs in CI, where
`evals/compare_databases.py` gives both the same inputs. On 29 December 5,283
of 5,287 inputs gave the same result, with month ends, negative and empty values among them ([CI run](https://github.com/ashdev-7/vouch/actions/runs/52628518853)). The other 4 were in
`paymentTermDueDays`. Two days before, 85 inputs of `invoiceOpen` differed too. The databases did not change: we stopped giving that
function currencies that do not exist, and the five differing inputs that were saved all had one.

- `invoiceOpen` differs: Oracle rounds to 2 places, PostgreSQL to the currency's precision. Our inputs do not show this, because both test currencies have 2 decimals. Every rule of it says so and cannot be `SUPPORTED`.
- `paymentTermDueDays` differs for fixed-day terms. From reading both versions: Oracle stops with an error when the day,
  offset or cutoff is empty, PostgreSQL gives 0, and month ends move differently. Its rules say so too.
- `add_months` differs at month ends. PostgreSQL uses our own version that follows Oracle.
- `AD_Sequence_Doc` has no PostgreSQL version. `nextidfunc` does not commit on its own there, and its rules say so.
- PostgreSQL has no Oracle error numbers. A rule that names one cannot be tested there.

## What a result means

- "Held" means no break was found in a stated number of tries. It never means proven.
- Only the values a harness may change are tested. A rule that is wrong elsewhere will hold, but with a named gap and
  at most `INSUFFICIENT_EVIDENCE`. The search for gaps (`core/blind.py`) compares names in the code. It cannot find what
  depends on the number of rows, on database settings, or on code outside the database.
- "Rules here are about an invoice that exists" is a chosen scope. What happens to missing documents is not tested.
- Our inputs were improved after the engine trial missed wrong rules, on 25 and 26 December. The trial is therefore a
  development test, not an independent score. The labelled rules are kept apart for that.
- Limits are found by reading words in the code. Numbers, products and common dates are tried. Other ways that we recognise, such as
  parts of a date, chance or powers, are named as not tested. A way that we do not recognise is missed.
- Of our 35 rules believed true only 12 are supported, 21 before the third audit. The others lack evidence, often because the code looks
  at the weekday. We prefer that to supporting a wrong rule.
- `not (x == 1)` is true when `x` is empty, because only `true` counts as true. In Oracle it would be unknown.
- Vouch reports what the old code does. It does not say whether that is right.

- `SUPPORTED_WITHIN_TESTED_DOMAIN` can still be wrong. A limit in the old code that depends on several values together
  is not aimed at. In the engine trial 66 changed rules held: 59 marked as not enough evidence, and 7 that are
  still true ([details](REVIEWS.md)).

## What a review cannot see

- It is not measured whether the cited lines ran. The review page says so.
- Gaps come from a limited search. "None found" does not mean that there are none.
- A doubt about a translated rule comes from words and numbers. On 19 real claims 6 raised one. It cannot see a wrong column or
  swapped dates, so the approver answers four questions about the original wording. No doubt does not mean a right translation.
- A saved rule is compared on the day of the run. Rules that use `today` were tested for that day only, so they are never
  called supported.

## The site

- Two demo accounts. There is no sign-up and no password change.
- Request limits are counted in memory, so a restart resets them. The login lock is kept in the database.
- The login lock uses the address that the host reports. On Render, faking it was tried on 27 December and no longer works.
- Runs are limited to one at a time for each user, and to 5 a day on the public site.

## The investigating agent

- It was measured on 24 cases made by the maker of Vouch, with one changed place each ([results](../evals/OPTIMISATION.md)).
- Explaining behaviour that no rule covers has only been tested with made-up AI answers.
- The tests with hostile and false comments were done on the rule-writing prompt, not on the agent's prompt. A misled agent
  still cannot pass a wrong rule, because the old program decides.
- Some behaviour needs more than the 8 levels our rule language allows. The agent then gives up, and the rule stays broken.
- A call that runs out of time is counted at its highest possible cost, because nobody knows what was charged.

## Rules from another tool

- An AI turns the wording into a check. If a check breaks, either the rule or the translation is wrong. A person must compare them.
- Only files of the catalogue can be tested, and triggers are not covered.
- A real file from the plugin loads (`evals/plugin_rules.json`). Its rules are now checks (`evals/results/draft.json`), but were run on 29 December ([report](../evals/REPORT.md)). The labels come from the developer, who is not an SQL expert.
- AI calls made through Claude Code show the price of the same tokens at API rates. Nothing was billed, and their time includes starting Claude Code.
- 15 of ADempiere's 64 cleaned files can be tested. Each new function needs a harness file written by hand, and nobody has measured how long that takes. This is the main limit to growth on the website. The [connector](../connector/README.md) needs no file, but tests less.

# Known limitations

**Oracle has run only in CI (26 December 2026),** in a throwaway container, never on a permanent server. The engine trial
below is from ADempiere's PostgreSQL versions.

## The sandbox is not a full ADempiere

- Foreign keys, check rules, triggers and `NOT NULL` (except on keys) are left out.
- `charAt` is our own small function. ADempiere ships it as Java.
- Five columns that `C_PAYMENT_V` reads are missing from the model file. We add them empty.
- Rows are made up. Payment schedules, several exchange rates at once and mixed currencies are varied little or not at all.

## The PostgreSQL trial is not evidence about Oracle

- `invoiceOpen` differs: Oracle rounds to 2 places, PostgreSQL to the currency's precision.
- `add_months` differs at month ends. The trial uses our own version that follows Oracle.
- `AD_Sequence_Doc` has no PostgreSQL version. `nextidfunc` does not commit on its own there.

## What a result means

- "Held" means no break was found in a stated number of tries. It never means proven.
- Only the values a harness may change are tested. A rule that is wrong elsewhere will hold.
- `not (x == 1)` is true when `x` is empty, because only `true` counts as true. In Oracle it would be unknown.
- There is no day-of-week function, so weekend rules cannot be tested.
- Vouch reports what the old code does. It does not say whether that is right.

## What a review cannot see

- It is not measured whether the cited lines ran. The review page says so.
- Gaps come from a limited search. "None found" does not mean that there are none.
- A saved rule is compared on the day of the run. Rules that use `today` were tested for that day only.

## The site

- Two demo accounts. There is no sign-up and no password change.
- Signing out removes the cookie, but a copied cookie stays valid until its 8 hours are over.
- Request limits are counted in memory, so a restart resets them. The login lock is kept in the database.
- The login lock uses the address that the host reports. Someone who can fake that address can get around the lock.
- Runs are limited to one at a time for each user, and to 5 a day on the public site.

## Rules from another tool

- An AI turns the wording into a check. If a check breaks, either the rule or the translation is wrong. A person must compare them.
- Only files of the catalogue can be tested, and triggers are not covered.
- A real file from the plugin loads (`evals/plugin_rules.json`). Its rules are now checks (`evals/results/draft.json`), but have not been run yet, because labelling comes first.
- AI calls made through Claude Code show the price of the same tokens at API rates. Nothing was billed, and their time includes starting Claude Code.
- The rule language has no day of the week. The AI could not state the weekend rule of `nextBusinessDay` as a check.
- The rule language does not accept `not in (...)`, only `not (... in (...))`. The AI sometimes writes the first form, and then a correct rule is refused.

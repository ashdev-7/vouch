# Known limitations

**Nothing has run on Oracle yet (25 December 2026).** All results so far come from ADempiere's PostgreSQL versions.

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
- Praman reports what the old code does. It does not say whether that is right.

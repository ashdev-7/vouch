# Decisions

One line each, newest last.

| Date | Decision | Why |
|---|---|---|
| 25 Dec | No `app/`, `core/`, `ai/`, `oracle/`, `jobs/` or `github/` code before session 1 | PRD 23. Setup, catalogue and `spikes/` only |
| 25 Dec | File contents come from raw.githubusercontent.com, the file list from the GitHub API | The API allows 60 calls an hour without a token. Every file is checked against its git hash |
| 25 Dec | `scripts/create_oracle_users.py` creates the users in Docker, CI and the cloud | One path instead of three |
| 25 Dec | `PRAMAN_RUN` sets `CURRENT_SCHEMA` instead of using synonyms | It needs no extra right |
| 25 Dec | Harness variables and observed values have a `label` | PRD 9.4 needs a description for each name, and the example has none |
| 25 Dec | Number variables may have a `step` (0.01 for money) | PRD 11.2 needs to know which numbers are money |
| 25 Dec | Each harness uses its own row keys and client. Two harnesses that disagree about a row stop the build | All units share one set of tables |
| 25 Dec | A tried value that its column would round or refuse is skipped | `NUMBER(10)` turns 0.5 into 1, and a true rule would look broken |
| 25 Dec | Whole dates only. `today` is part of the attempt's input, stored as a real date | Otherwise an attempt cached today would be wrong tomorrow |
| 25 Dec | The cache key also covers the code of every called unit | `invoiceDiscount` depends on `paymentTermDiscount`. The PRD key covers only the unit itself |
| 25 Dec | `env_error` and `timeout` results are never reused from the cache | A sandbox fault would otherwise be remembered for ever |
| 25 Dec | `concat` writes 0.5 as `.5` | That is what Oracle does |
| 25 Dec | Five empty columns added to `C_BPARTNER` | `C_PAYMENT_V` reads them, but the model file at this commit does not have them |
| 25 Dec | Base case of `paymentTermDiscount` has its first discount date on a Saturday | The engine trial missed a wrong rule because the base case was too far from the edge |
| 25 Dec | SQL stays compatible with Oracle 19c | The free cloud database may be 19c, while Docker is 23 |
| 25 Dec | `invoiceDiscount` has tolerance 0 and a 12.34 test value. PRD section 8 changed to match | 0.005 hid "rounds to 3 places". The developer agreed |
| 25 Dec | The developer lifted the rule in the first line: product code starts before session 1 | Time. The metric stays a proposal until session 1, and the notes will say that building had begun |

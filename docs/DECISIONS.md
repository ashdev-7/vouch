# Decisions

One line each, newest last.

| Date | Decision | Why |
|---|---|---|
| 25 Dec | No `app/`, `core/`, `ai/`, `oracle/`, `jobs/` or `github/` code before session 1 | PRD 23. Setup, catalogue and `spikes/` only |
| 25 Dec | File contents come from raw.githubusercontent.com, the file list from the GitHub API | The API allows 60 calls an hour without a token. Every file is checked against its git hash |
| 25 Dec | `scripts/create_oracle_users.py` creates the users in Docker, CI and the cloud | One path instead of three |
| 25 Dec | `VOUCH_RUN` sets `CURRENT_SCHEMA` instead of using synonyms | It needs no extra right |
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
| 25 Dec | `CLAUDE.md` stays outside the repository | The developer asked for it |
| 25 Dec | `messages.create` with a JSON schema instead of `messages.parse` | `parse` raises an error on a bad answer and loses the token counts, so the cost could not be logged |
| 25 Dec | A call is refused if its highest possible cost would pass a limit | A limit checked only after spending is not a limit |
| 25 Dec | Migration 002 adds `preflight` and `run.idempotency_key` | The PRD asks to store both, but its schema has no place for them |
| 25 Dec | Behaviour that the AI could not express is stored as a `cannot_test` rule | PRD 4.4 and "no silent drops" |
| 25 Dec | The gaps step tries up to 100 more inputs of its own | Inputs that no rule asks for are never run otherwise, so their behaviour would stay hidden |
| 25 Dec | "Every variable in `when` was varied" looks at all inputs tried, not only the matching ones | For "payment date is empty" the matching inputs always have the same value |
| 25 Dec | An Oracle error that is not on the list in PRD 11.3 counts as our fault | Blaming a rule wrongly is worse than stopping a unit |
| 25 Dec | Units that share a table with a unit that commits take turns | A committed test value would show up in the other unit's checksum |
| 25 Dec | Only the newest version of a rule can be decided. Earlier ones are shown as history | Approving a corrected rule and rejecting its old version would be double work |
| 25 Dec | Coverage by code block is not built. `blocks` stays empty | Second in the cut order (PRD 2.4), and it cannot be tried without Oracle |
| 25 Dec | The repair prompt gets the whole unit, not only the cited lines | A wrong rule often cites the wrong lines |
| 25 Dec | ADempiere's files are fetched while the image is built | The free host sleeps, and fetching at each start would slow every wake-up. The image is not published |
| 25 Dec | `docker compose --profile full up` instead of plain `up` | One file serves both ways, and the quick way must work without any settings |
| 25 Dec | Experiments that turned out useful moved from `spikes/` to `evals/` | They now produce the evidence for the reports |
| 25 Dec | The product is called Vouch. Until tonight it was Praman, and older commits still say so | The developer chose it |
| 26 Dec | Vouch also tests rules that another AI tool wrote | Anthropic's official plugin already extracts rules well. Testing them against the old program, before anything is built, is the part it leaves out |
| 26 Dec | The AI that translates such a rule never sees the code | If it did, it could repair a wrong rule without telling anybody, and the test would pass |
| 26 Dec | An imported rule never gets high confidence, and approving it needs a tick | A person must compare the original wording with our check, because the translation itself can be wrong |
| 26 Dec | A number in our check that the original wording does not mention lowers confidence to low | It is the simplest sign of an invented condition, and it needs no AI |
| 26 Dec | Rules in the file that we cannot test are listed with the reason | "No silent drops" also holds for other tools' rules |
| 26 Dec | The plugin's defect note and open question are part of the original wording | The first real file showed that a rule's correct behaviour can be in its defect note. Dropping it would be unfair to the plugin |
| 26 Dec | On the developer's computer the AI calls can go through Claude Code (`VOUCH_AI=claude-code`) | No API key yet. Same prompts, models, answer checks and log. Public mode refuses it, because a personal plan is not for serving other people |
| 26 Dec | Rules for the eval are drafted without opening the test database | No verdict can be seen before labelling, because none exists |
| 26 Dec | 40 of the drafted checks are labelled (138 at first, 178 after the second draft): one for each of the plugin's 19 rules, 21 of ours, chosen at random with a fixed seed | Labelling all would take days. A random choice made before any test cannot favour us |
| 26 Dec | A connection that the driver closes while stopping a slow call counts as a timeout | Found by the first Oracle run in CI. Before, one slow call stopped the whole unit |
| 26 Dec | Hostile comment H08 moved from `nextidfunc` to `currencyConvert` | The AI writes no rules for `nextidfunc` even without the comment, so the case tested nothing |
| 26 Dec | Metric agreed: wrong rules approved, and time per rule | Confirmed in the chat with the database professional. Detection and false alarms come from the labelled rules |
| 26 Dec | "No break found" now also says that this does not prove the rule | The database professional asked for it |
| 26 Dec | Each job has a lease number, and unit locks live in PostgreSQL | Two copies run during a redeploy. A frozen worker saved every rule twice (`tests/test_two_copies.py`) |
| 26 Dec | `VOUCH_WORKER=off` makes a copy that only serves pages | Web and workers can grow separately without a second image |
| 26 Dec | A rule is never "high" while something that could matter was not tested | Two outside reviews found it: "no payment date means no discount" passed 100 tests with high confidence, but the code has a payment schedule branch that we never tested |
| 26 Dec | A program looks for these gaps in the code, and a test fails if one is neither tested nor named | A list written by hand is what failed. The search found gaps in 13 of the 15 units |
| 26 Dec | A gap counts only for rules that can meet it (`matters_if`) | A warning on every rule would soon be ignored |
| 26 Dec | Approving a rule with a named gap needs a tick | The person takes over exactly the part that the tests could not cover |
| 26 Dec | Half of the inputs now mix many values while the rule's condition stays true | With payment schedules added, the wrong rule still passed: it breaks only if four values are special at once |
| 26 Dec | Inputs also aim at half a cent and at zero inside `round(...)` | Changed rules survived because the old code treats amounts below one cent as zero |
| 26 Dec | `weekday(date)` and `not in (...)` added to the rule language. `not in` with an empty value is false, as in Oracle | The AI wrote both, and correct rules were refused |
| 26 Dec | A label describes the code for all data, also data that our tests never make. The label page no longer shows our test rows | Otherwise labels would repeat the blind spots of the tests, and the score would hide them |
| 26 Dec | The score also counts wrong rules with high confidence, and misses with and without a named gap | The first must be 0. It is the most dangerous mistake Vouch can make |
| 26 Dec | Both AI steps see which rows exist. The rules for labelling were drafted again and chosen again | No label and no verdict existed. The first drafts did not know which records exist and were wrong for a trivial reason |
| 26 Dec | A correction may use the other side of a flag, such as `== 'N'` when the code says `= 'Y'` | The guard against dodging refused a right correction |
| 26 Dec | The public site tests on PostgreSQL inside its own container, not on Oracle Cloud (PRD 25.1) | Oracle Cloud needs a credit card. Better than the PRD's fallback of saved results only, because a visitor can test something. Every run and pull request names the database |
| 26 Dec | Units whose two versions are known to differ say so on every rule, and never get high confidence | The code shown is Oracle's, so a difference is something that was not tested |
| 26 Dec | The same inputs run on both databases in CI | It measures how far a PostgreSQL result can be trusted. The first run found one more unit that differs, `paymentTermDueDays`. CI now fails if a difference is not declared |
| 26 Dec | The public site starts without an AI key or a GitHub token, and says what is missing | Deploying should not wait for them |
| 27 Dec | Alerts, a pause after 5 failed AI calls, an audit download and a tested backup | All were on our own list of what is missing before a customer could use it. Workspaces, more webhooks and sign-up stay out: no user asked for them |
| 27 Dec | Impact page and retest, although new features come last. The developer asked for them | The PRD already marks approved rules as out of date (US-9), but gave no way to see why or to test them again |
| 27 Dec | A rule in a retest is never corrected by the AI, and passing is not an approval | A person approved exactly this rule. If it breaks, a person must see that |
| 27 Dec | An approved rule that breaks in a retest becomes out of date, also when the code did not change | Otherwise a rule proven wrong could still be published |
| 27 Dec | A function counts as used only if it is called with brackets | `DocumentNo` is both a function and a column. Matching names alone gave false links |
| 27 Dec | A quoted line that moved is found again. If it is gone or appears twice, the quote is left out | Showing the wrong line would be worse than showing none |
| 27 Dec | The first page is a dashboard. Starting a run moved to `/runs` | A person should see at once what needs them. The numbers use the same definition as the review page |
| 27 Dec | Signing out is remembered in the database, by a hash of the session | A signed cookie alone cannot be taken back. Other people on the same demo account stay signed in |
| 27 Dec | On Render the visitor's address comes from Cloudflare's own header | The visitor can make up `X-Forwarded-For`, and dodged the login lock with it |
| 27 Dec | A broken rule gets one question first, then an agent that may run the old program | An agent alone was not better on the first 12 cases and cost four times as much. Together they were better on 12 new ones |
| 27 Dec | The agent chooses values, our code runs them. This replaces "the AI has no tools" in PRD 17 | It can learn from the program without being able to do anything else |
| 27 Dec | Up to 2 unexplained behaviours for each unit go to the agent, but not in runs with another tool's rules | Otherwise our own rules would be mixed with the ones being checked |
| 27 Dec | An answer may be 40,000 tokens long when writing rules | 2 of 12 real answers were longer than the old limit of 16,000. The live site would have refused them |
| 27 Dec | Version V0 in the evals reads with the stronger model | Beating the cheap model would prove little |
| 27 Dec | Up to 3 broken rules of a function wait for the AI at the same time. The old program still runs one input at a time | Waiting for the AI is most of the time. One connection to the old program keeps undoing simple |
| 27 Dec | A part of a rule that no input reached is a gap, and prevents high confidence | An outside review: "capped at 100%" held with high confidence, because no input went above 100 |
| 27 Dec | A connector for Claude Code (MCP), for any PostgreSQL database. It adds to the PRD | Two reviews asked for it. It answers "only ADempiere", and an engineer does not have to leave their tool |
| 27 Dec | The connector never calls a model and has no tool to approve | One agent, not two. An agent must not approve its own work |
| 27 Dec | The connector only reads, and refuses superusers | It runs on databases that we do not know |
| 27 Dec | Five verdicts replace high, medium and low confidence | An audit found wrong rules with high confidence. "Supported within the tested domain" says what we know, "high" says more |
| 27 Dec | An imported rule never goes above `REQUIRES_BUSINESS_APPROVAL` | Our tests cannot tell if the translation means the same as the original sentence |
| 27 Dec | A missing number is a doubt only if a claim became exactly one check | With worked examples it fired on 17 of 19 real claims, and a warning that is always there is not read |
| 27 Dec | An approval ends when the code, our tests, the engine or the database change | It was given for evidence that no longer exists |
| 27 Dec | A request that timed out costs its highest possible price in the budget | We do not know what was billed, and a budget must not guess low |
| 27 Dec | Users bring their own Oracle code through the connector, not through a generated setup file | No file for a person to confirm. What was not varied is named, so such a rule is not called supported |
| 27 Dec | On Oracle the connector calls a function from a query, and refuses code with its own transaction, dynamic SQL, sequences or parts we cannot read | Those could save changes even in a read-only transaction |
| 27 Dec | The engine is not tuned again with the engine trial, although it lost 3 changed rules | They are marked as not enough evidence, and tuning on the same set proves less each time |
| 27 Dec | A branch of a rule counts as reached only if one input meets its whole condition | An audit: four conditions were each true at some time, never together, and the rule was supported |
| 27 Dec | The sentence says what happens to empty values. The check does not change | The same formula read differently by a person and by our code |
| 27 Dec | On PostgreSQL a function with a text argument is never supported in the connector | `''` is a value there, and our language follows Oracle, where it is empty |
| 27 Dec | Vouch wipes only an empty database or one with its own marker | One wrong address was enough to lose somebody's tables |
| 28 Dec | The record of the connector is a chain of hashes, without a signature | The agent runs as the same user and could read any key of ours. We say that it shows changes and does not prevent them |
| 28 Dec | Each saved result names its engine, and a test fails if the engine has changed since | Numbers of an old engine stood next to the new ones |
| 28 Dec | A limit in the code is tried or named. This costs support: 12 of 35 true rules, before 21 | A third audit got 8 wrong rules supported. A missing "supported" costs a look, a wrong one costs trust |
| 28 Dec | An approver of an imported rule answers four questions instead of one | Code cannot see a wrong column or swapped dates, so it must not look as if it had |
| 29 Dec | Ten more rules to label, by the same fixed choice as the first 40, taken before anyone looked at them | The guidelines ask for 50 cases. Picking them by hand after the first scores would be choosing our own exam |
| 29 Dec | A rule sees only the columns of the record that was asked for (`of:` in a harness file, `core/seen.py`) | Three true rules were called wrong, because the rule knew a precision that the program could not find |
| 29 Dec | We fixed what the first scores showed, and publish both scores | Hiding the first ones would make the second look like a blind test |
| 30 Dec | `of:` can name several arguments, because two currencies pick a rate | In the first full run with real AI, two correct rules were rejected for a rate that the program could not find |
| 30 Dec | A stored currency can only be one that exists (`low` and `high` in four setup files) | A rule was rejected for an invoice in currency -1. The tries this saved found a wrong rule that had been missed |
| 30 Dec | A saved run is packed (`run.json.gz`) | 1 MB in the repository and not 15 |
| 30 Dec | One more full run, above the $10 for the project | The developer decided it. The live site needs a run made with today's setup files, and the calls are not billed |
| 30 Dec | The pages are redesigned, as a product: a public first page, a menu at the side, and review as an inbox with the rules, the evidence and the decision beside each other. Colour is for results and for what can be clicked. This replaces "one accent colour, no decoration" (PRD 16.1) | The developer could not find their way through their own site. Then nobody else can |
| 30 Dec | Everyday words on the pages: "check" for a run, "function" for a unit, "passed" for held. The code and the published files keep the exact terms | A new person should not have to learn our words first. The exact verdict is under "Show details for experts" |
| 30 Dec | Review starts with the rules that have the best evidence, not with the broken ones (PRD 16.3), and only rules that can be approved count as waiting | In the saved run, 58 of 140 "waiting" rules could not be approved. The wrong ones have their own list |
| 30 Dec | The typeface Hanken Grotesk is in the repository, 34 KB, with its open licence | The pages load nothing from other sites, and system fonts look different on each computer |
| 30 Dec | `app/static/app.js`, 20 lines: finds a rule in the list, and J and K go to the next and previous rule | The review page works without it |
| 31 Dec | The first page is a game: bet on three real rules, then their recorded tests are replayed as the line of a lie detector | Reading about Vouch convinced nobody. Being wrong about a rule yourself does. The data comes from the saved run (`scripts/make_bets.py`), and a test compares them |
| 31 Dec | Black for what can be clicked, chart paper as the ground, and the same line on Home and Review | One look that people remember, and it shows real results |
| 31 Dec | Load tests run in CI against a copy, with several processes through `WEB_CONCURRENCY` | The live site is on a free plan, and a load test there would measure the plan |
| 31 Dec | SonarQube runs as a container in CI and only reports | No account and no code sent elsewhere. The tests decide whether an update goes live |
| 31 Dec | A rule that survives 300 inputs faces a second round (`core/deep.py`): up to 1,500 more mixtures, and each date moved through every day of two years | One test takes about a millisecond. "Not every such date was tried" was the most common reason for not supporting a rule. These runs are compared and counted, but only a mismatch is stored |
| 31 Dec | Survivors are also run with a time of day on each date (`core/clock.py`) | The gap was only named before. Now it closes, or shows an example where the hour changes the answer |
| 31 Dec | The rule language has `unaffected_by(x)`: changing only x never changes the result | The AI saw such behaviour and could only report it as untestable. It is tested with pairs of inputs that differ in x |
| 31 Dec | The AI must state what happens for empty values as rules, and may return 14 rules instead of 8 | 56 of 140 statements in the last run could not be tested, and many of those were plain rules |
| 31 Dec | Rules with full evidence and no open gap can be approved together on one page (`app/web/sign.py`). Each is shown in full, and each gets its own decision with name, reason and time | People should spend their time on the doubtful rules. A person still has to read and sign. Imported rules stay one by one, because somebody has to compare the wording |
| 31 Dec | A rule that breaks only where PostgreSQL is known to differ from Oracle is blocked, not disproved, and the AI does not correct it (`postgres/sandbox.py`) | A full run called four right rules about `paymentTermDueDays` wrong, and the AI then changed them. The run was not published |
| 31 Dec | An answer may be 24,000 tokens long when writing rules, not 40,000 | The limit was set for Haiku. The longest of 598 answers by Sonnet had 16,928. Every call holds back its worst price, and at 40,000 one call took $0.42 of the $0.50 for a run |
| 31 Dec | A correction may keep every condition of the rule that broke | Our check against dodging refused good corrections of `invoiceOpen`, because the first rule already said `doc_type == 'ARI'`. Only a condition that the AI adds can be a dodge |
| 31 Dec | On PostgreSQL all values of a test are set in one statement | Most of the time went into waiting for answers to small updates |
| 31 Dec | A rule that survives is tested once more with the same facts stored in another way: one amount in several allocations, a draft allocation, none, an older rate, a fixed euro rate (`core/retell.py`). Where a rule names a first and a second amount, a third allocation is added too. A difference is shown as an open gap with its example, not as a wrong rule | A new input for a second allocation would have changed the meaning of rules that were already labelled |
| 31 Dec | Rules about allocations now cover only currencies with 2 decimals and a stored rate that is valid that day. The approver sees this as the scope of the rule | It was an untested gap before. The rules name one rate and round to 2 places, so another case needs another rule |
| 31 Dec | A saved run can be tested again without AI (`scripts/retest_run.py`), as long as nobody has decided on it | A changed engine makes the evidence out of date, and then no rule can be approved. A new AI run would give other rules |
| 31 Dec | Statements with a table or user name in them are built in `oracle/sql.py`, which refuses anything but a plain name | SonarQube marked these lines. The names came from our own files, but nothing checked that |
| 31 Dec | A load test that cannot run is a red job. A slow result is not | The job was green for a day without opening a single page |
| 31 Dec | A quiet connection stays open for 75 seconds, not 5 | In a trial with 100 visitors who waited about 5 seconds, 52 lost their connection. With 75 seconds none did |

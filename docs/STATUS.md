# Status

**Thursday 31 December 2026.** The developer lifted the "no product code before session 1" rule, so the product
is built ahead of the schedule. On 26 December it ran on a real Oracle for the first time
([CI run](https://github.com/ashdev-7/vouch/actions/runs/51838323386)), and with real AI answers on the developer's computer (`evals/results/draft.json`).

## Built

| What | Evidence | Still missing |
|---|---|---|
| `core/`: language, sentences, inputs, judging, gaps, verdicts | `tests/test_language.py`, `test_render.py`, `test_judge.py`, `test_blind.py` | |
| Oracle sandbox and preflight | Error sorting in `tests/test_oracle.py` | All Oracle steps passed in the [CI run of 26 December](https://github.com/ashdev-7/vouch/actions/runs/51839362770). No Oracle Cloud: it needs a credit card |
| PostgreSQL test database for the public site | `tests/test_postgres.py`, local golden checks | [CI run](https://github.com/ashdev-7/vouch/actions/runs/51986661591): within Render's free limits the first page came after 84 s, with 158 of 512 MB used. In the [run of 29 December](https://github.com/ashdev-7/vouch/actions/runs/52628518853), 5,283 of 5,287 inputs gave the same result as Oracle ([what they do not reach](LIMITATIONS.md)) |
| AI extraction and repair, with a budget and a log | `tests/test_ai.py`, with made-up answers, and [a real run](../evals/AI_RUN.md) | |
| Agent that corrects rules by experiment and explains uncovered behaviour | `tests/test_investigate.py`, and correcting was measured with real AI ([results](../evals/OPTIMISATION.md)). It also ran in [the real run](../evals/AI_RUN.md) | A check of its explanations by a person |
| Connector for Claude Code, on any PostgreSQL or Oracle database | `tests/test_connector.py`, `test_connector_oracle.py`, `test_mcp.py`, and [a real run](../evals/results/connector-shop-1.json) | Use by somebody else, and on a real company's Oracle code |
| Import of rules from Anthropic's plugin | `tests/test_claims.py`, with a real file of 19 rules | A real AI translation |
| Home page: what needs a person, state of each function, system, cost, activity | `tests/test_home.py` | |
| Pages for people who are new: four steps with live numbers, a public first page with a game on real recorded tests (`tests/test_bets.py`), review as an inbox, rules as When and Then, "How it works" | `tests/test_plain.py`, and looked at in a browser, also at phone width | Somebody new who uses it without help |
| A hostile test of our own app, 27 December: 16 bugs found and fixed | `tests/test_hostile.py` | |
| Impact page and retest of approved rules, without AI | `tests/test_impact.py`. The map agrees with the hand-written catalogue for all 15 units, code and tables | Use with really approved rules |
| Queue and worker: resume, cancel, no double work | `tests/test_app.py` | |
| Site: login, runs, review, operations, study | `tests/test_app.py`, and opened in a browser | The study page needs labelled rules |
| GitHub pull request | `tests/test_app.py` and `test_github.py`, against a fake GitHub | A real pull request |
| Replay of a recorded run | `tests/test_app.py`, and a real run saved on 30 December | A look at it on the live site |
| Eval tools | `tests/test_eval_sets.py` | A second person who checks the 50 labels |
| CI, Docker, Compose, Render | All four CI jobs green, with the Docker build ([CI run](https://github.com/ashdev-7/vouch/actions/runs/51839362770)) | Compose, Render |

**The same on Oracle and PostgreSQL:** golden inputs 6 of 6 and golden rules 9 of 9 (`evals/results/golden-oracle.json`).
Until 30 December, 35 of 35 rules believed true held in the engine trial, and 251 of 317 changed rules were disproved, the same on both
(`evals/results/engine-trial-oracle.json`). With the second round it is 254 on both ([CI run](https://github.com/ashdev-7/vouch/actions/runs/52935020254)). An older engine disproved 277. The other 40 were then tried on PostgreSQL with five times
as many inputs, and one more broke (`evals/results/engine-trial-postgres-deep.json`).
The author of the engine wrote these rules and improved the engine with them, so this is **not** Vouch's accuracy.

## Changed after two outside reviews, 26 December

They found a wrong rule with high confidence, because a branch of the code was never tested. Now a program looks for
such gaps, the setup files cover many more cases, inputs reach rare combinations, and what stays untested is shown to
the approver. Reasons are in `docs/DECISIONS.md`. The changed setup files, golden
rules and new language cases passed on a real Oracle in CI
([run](https://github.com/ashdev-7/vouch/actions/runs/51913760482)). Its result files are in `evals/results/`.

## Changed after three more reviews, 27 December

Wrong rules could hold with high confidence when no input passed a limit in the rule or in the code. Both are fixed, and what
the reviews said is answered in [REVIEWS.md](REVIEWS.md). The Oracle numbers above are from before.

## Changed after an audit of the code, 27 December

All its P0 and P1 points are fixed except two that need a person: labels, and a real run with a key and a token. "Confidence" is
replaced by five verdicts, a PostgreSQL result never counts as an Oracle one, and approvals end when their evidence changes.
Details and numbers: [REVIEWS.md](REVIEWS.md). On a real Oracle all of it passed
([CI run](https://github.com/ashdev-7/vouch/actions/runs/52142757949)) except the connector. That took two
corrections, and now [all five CI jobs are green](https://github.com/ashdev-7/vouch/actions/runs/52144918241).

## Changed after a second audit, 27 December

It found 12 wrong or unproven rules that were called supported. All were real and are fixed. The tests pass on PostgreSQL and on a
real Oracle ([CI run](https://github.com/ashdev-7/vouch/actions/runs/52152398066)). What is still open is listed in [REVIEWS.md](REVIEWS.md).

## Changed after a third audit, 28 December

It found one more way to support a wrong rule, and seven smaller faults. All that code can fix is fixed ([REVIEWS.md](REVIEWS.md)). Its two
remaining points need a person: labels, and one real AI run with a real pull request. `tests/test_github_real.py` is ready for the second.

## Changed after the first scores, 29 December

50 labelled rules were scored for the first time. They showed four mistakes in Vouch, all fixed and tested in `tests/test_seen.py`. The biggest:
a rule was told the precision of a currency that does not exist. The engine trial then disproved 252 of 317 changed rules and not 280,
because 28 of the earlier ones were disproved only by that mistake ([every case](../evals/FAILURES.md)).

## Changed after the first full run with real AI, 30 December

The whole app ran on 14 functions on the developer's computer, with real AI through Claude Code. Three mistakes of Vouch came out, all fixed
and tested in `tests/test_seen.py`: a rate was not tied to its two currencies, an invoice could have a currency that does not exist, and
approvals made on Windows would have been outdated on the live site. With all three fixed, 10 of the AI's 76 testable rules are wrong
([the ten](../evals/AI_RUN.md)). The engine trial is now at 251 of 317, because one catch needed a currency that does not exist.

A second run with nothing changed since gave 11 wrong rules of 84. The AI's corrections of 9 of them held. This run is saved in
`evals/recorded/run.json.gz`, so the live site can show it, and its rules can be approved and published there without an AI key.
That was tried with a fake GitHub (`tests/test_app.py`).

## Changed on 31 December

- **A second, larger round of tests** for every rule that survives the first ([how](ENGINEERING.md)). It also tries every day of two years, day
  counts, and hours. On the labelled rules: 0 of 22 wrong rules supported, 13 disproved, no false alarm, 16 of 28 true rules supported.
- **The same facts, stored in another way** ([code](../core/retell.py)): several allocations, older rates, fixed euro rates. It showed that the old
  program rounds each allocation, so two allocations can leave one cent more than one.
- **Rules can say that something changes nothing**, and Sonnet writes the rules.
- **A fourth full run** ([numbers](../evals/AI_RUN.md)), saved for the live site: 16 of 167 rules were wrong, and the AI corrected all 16. Two met a
  real mistake in the old program.
- **The third full run.** Two mistakes of Vouch were found on the way and fixed: right
  rules were called wrong where PostgreSQL differs from Oracle, and good corrections were refused.
- **Solid rules can be read and signed on one page.** Doubtful ones are still decided one by one.
- **SonarQube** found 0 bugs, 0% repeated code and 88.6% test coverage, but 15 security findings and a security rating of D
  ([CI run](https://github.com/ashdev-7/vouch/actions/runs/52935020254)). After the fixes 2 were left, with a rating of C
  ([CI run](https://github.com/ashdev-7/vouch/actions/runs/52946358041)): the random wait before a retry. That is changed too, and the next run has to show the rating.
- **JMeter had never opened a page in CI**, although the job was green. Three mistakes in the script, fixed. The result of 31 December
  ([run](https://github.com/ashdev-7/vouch/actions/runs/52955232836)), on a GitHub computer and not on the live site:

| People at once | Processes | Pages that failed | 95% of pages within |
|---|---|---|---|
| 100 | 1 | 0 of 1,367 | 17 ms |
| 1,000 | 1 | 234 of 12,764 | 1,149 ms |
| 1,000 | 3 | **0 of 13,479** | 97 ms |
| 3,000 | 3 | 10,224 of 36,031 | 1,793 ms |

  Every failure is our own answer "very busy, try again". The [run before](https://github.com/ashdev-7/vouch/actions/runs/52946358074) also lost connections, 9 with 1,000 people and
  3 processes: the server hung up after 5 quiet seconds, just when somebody clicked. It now waits 75. The live site runs one process, so it is not made for 1,000 people.

Still open: approvals of the saved run by the developer, a real pull request, and the limits for AI spending on
the live site. They are $0.50 for a run, and one function costs about $0.43.

## Scored on Oracle, 31 December

The 50 labelled rules on a real Oracle: 0 of 22 wrong rules supported, 13 disproved, 0 of 28 true rules called wrong, 17 supported
([CI run](https://github.com/ashdev-7/vouch/actions/runs/52935020254)). One changed rule outside this set was supported and is wrong ([why](../evals/FAILURES.md)). In the
[next run](https://github.com/ashdev-7/vouch/actions/runs/52946358041) it no longer is, and the scores are the same.

## Scored on Oracle, 29 December

The 50 labelled rules give the same scores on a real Oracle as on PostgreSQL: 0 of 22 wrong rules supported, 11 of 22 disproved, 0 of
28 true rules called wrong ([CI run](https://github.com/ashdev-7/vouch/actions/runs/52628518853), [report](../evals/REPORT.md)). Oracle could also test the three rules
that PostgreSQL cannot. All three held with too little evidence, and two of them are labelled wrong.

## Live since 27 December

https://vouch-69mb.onrender.com on Render's free plan. Checked from outside: the login page, both databases answer, pages need a login, http goes to
https, and the security headers are there. No AI key and no GitHub token on it yet.

## Next

`docs/GUIDELINES.md` holds every programme requirement, its true status and the order of work. It decides what comes
next. No new features before every cause for rejection is gone.

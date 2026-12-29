# Outside reviews, and what we did

On 27 December 2026 the developer had other AI models review Vouch as harshly as they could. They read the documents, not all of the code.
These are not users. This is what we checked and changed.

## They were right, and it is fixed

| What they said | What we found | Fix |
|---|---|---|
| Wrong rules get high confidence. Example: "the discount is capped at 100%" | **True.** We wrote 8 wrong rules. 3 held with high confidence and no warning, because no input went past the limit in the rule | Inputs aim past every limit in a rule. A part that no input reached is named and prevents support. All 8 now break (`tests/test_unreached.py`) |
| The same for limits in the old code | **True.** We tried 45 where the code caps at 45, but never 46 | One step past each number in the code is tried too |
| It is only a demo around ADempiere, and each function needs a file written by hand | **True until now** | The [connector](../connector/README.md) works on your own database without a setup file, with the limits listed there |
| It should live in Claude Code, not only on a website | Agreed | The same connector. Claude Code is the only agent, and Vouch never approves |

After these fixes 278 of 317 changed rules broke, before 277. An audit of the code later that day found more.

## The audit of the code

It read the code and ran it. Its strongest point was that wrong rules still got high confidence.

| What it found | Fix | Test |
|---|---|---|
| Wrong rules with high confidence, for amounts below zero, far above the usual, or with other codes | Extreme values are tried. "High, medium, low" is gone. There are five verdicts, and each rule lists the range that was tested | `test_false_confidence.py`, `test_verdicts.py` |
| A result from PostgreSQL looked like one from Oracle | Each rule and each attempt names its database. `oracle_verified` is true only if all of them ran on Oracle | `test_app.py` |
| Our replacements for Oracle functions were not named | The approver sees them | `test_postgres.py` |
| A rule that says nothing could hide unexplained behaviour | A gap closes only through a rule about that value | `test_judge.py` |
| A time of day was cut off silently | It is kept, or the rule is refused | `test_judge.py` |
| A translation that dropped a condition or turned a comparison around went unnoticed | Both raise a doubt for the approver | `test_claims.py` |
| An approval survived a change of our tests | It ends when the code, tests, engine or database change | `test_impact.py` |
| Three requests that timed out were logged as one, for $0 | Each has a row, at its highest possible cost | `test_ai.py` |
| Text from an AI could add links and mentions to a pull request | Escaped | `test_github.py` |
| Nobody can bring their own Oracle code | The connector now opens Oracle too | `test_connector_oracle.py` |

Effect ([trial](../evals/results/engine-trial-postgres.json), [new wrong rules](../evals/results/held-out-postgres.json)), on PostgreSQL:

- All 35 rules believed true still hold. 22 are supported, and 13 lack evidence because something named was not tested.
- **275 of 317 changed rules are disproved, 3 fewer than before.** Extreme values use up some of the tries: 6 rules were lost
  and 3 gained. All 6 are marked as not enough evidence.
- 8 changed rules are supported. We read each one: they are narrower than the original and still true.
- None of 19 new wrong rules is supported. All are disproved. We wrote them ourselves, so this is not an independent score.

On a real Oracle these fixes passed too ([CI run](https://github.com/ashdev-7/vouch/actions/runs/52142757949)), except the connector. It needed two
corrections and passes [since the third run](https://github.com/ashdev-7/vouch/actions/runs/52144918241), on four small functions that we wrote.

## The second audit

It attacked the fixes above with new wrong rules, and we ran its script ourselves. **All 12 false "supported" verdicts were real.**
We had fixed the examples and not the kind of mistake.

| What it found | Fix |
|---|---|
| Rounding in the third decimal or later went unnoticed | Inputs with up to 6 decimals. The tested range names the decimals, and a range without them is a gap |
| "If A and B and C" counted as reached when each was true at some time | The whole condition must be true for one input. Inputs aim at it |
| The sentence said "is not D" and hid what happens when the value is empty | The sentence says it |
| In the connector: tables in newer SQL bodies, limits in called functions, other ways to ask for the time, capital letters | Each is found and tried, or named as not tested |
| Timeouts did not reduce support | They prevent it |
| An approval survived a change of the PostgreSQL function that really ran | That code is part of the fingerprint |
| A wrong address could wipe somebody else's database | Only an empty database, or one that Vouch marked, is wiped |
| A lost connection stopped the connector | It connects again |
| The record was a plain file, without single runs and refusals | Every call has a line that holds the hash of the line before. A changed line shows. A file written again as a whole does not |
| A database user could write files from a read-only transaction | Users with such rights and functions that could do it are refused |

After this, 281 of 317 changed rules are disproved, 29 lack evidence and 7 are supported and still true. **We know these examples now, so
passing them proves little.** The next set of wrong rules has to come from somebody else. On a real Oracle none of the
five wrong rules for the website is supported either ([CI run](https://github.com/ashdev-7/vouch/actions/runs/52152398066)).
Still open from this audit: separate roles for starting, approving and publishing.

## The third audit, 28 December

It wrote 9 new functions with a limit in plain sight. **Eight wrong rules were supported, with nothing listed as not tested.** This time we first
added seven cases of our own that it had not listed. All seven failed too, so the mistake was a kind, not eight examples.

| What it found | Fix |
|---|---|
| Limits like `.75`, `5e6`, `x-500` or `to_date(...)` were dropped in silence | `core/limits.py`: every limit is tried or named, for each argument alone |
| A rule true only today was supported | A rule that names `today` lacks evidence, and the date is shown |
| One rule without a sentence lost all rules of the unit | Only that rule is marked as not testable |
| An approval survived a change in a file we had forgotten to list | All of `core/` counts, no list |
| The connector left a lock behind, and its limit of 5 tests was only a request | Locks are refused or freed. Code refuses the sixth test, and stops a test after 60 seconds |
| Right and wrong translations got the same warning | The noisy check is gone. The approver answers four questions |
| A closed pull request counted as published | Only an open or merged one counts |

One piece of advice did not survive our data: checking every number of a wording that was split into several checks warned on 18 of 19 real
translations. We check only periods, such as "10 days". The price of all this: 12 of 35 true rules are supported, 21 before.

## They are right, and it is still open

| What they said | What it needs |
|---|---|
| No score on rules labelled by a person | Done for 50 rules, by the developer. A second person should check them |
| No user has tried it, and no before and after | A tester |
| The metric was agreed after building began | Cannot be undone. The discovery notes say so |
| No real pull request, no real AI run on the live site | A token and a person who approves. A [real run](../evals/AI_RUN.md), made on the developer's computer, is saved for the live site |
| Not compared with Claude Code alone | Part of the main score |
| The agent's prompt was not tested with hostile comments | A test like the one for the rule-writing prompt |
| Vouch cannot tell a business rule from an old bug | It never will. It shows the behaviour, and a person decides if it is wanted |

## We do not agree

| What they said | Why |
|---|---|
| Replace our rule language with Python or SQL | Then text written by a model would run as code |
| Split it into several services | One developer, 5 runs a day |
| Delete the website | The person who approves is often not the one with a terminal, and approving must not be up to the agent |

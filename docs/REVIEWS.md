# Outside reviews, and what we did

On 27 December 2026 the developer had other AI models review Vouch as harshly as they could. They read the documents, not all of the code.
These are not users. This is what we checked and changed.

## They were right, and it is fixed

| What they said | What we found | Fix |
|---|---|---|
| Wrong rules get high confidence. Example: "the discount is capped at 100%" | **True.** We wrote 8 wrong rules. 3 held with high confidence and no warning, because no input went past the limit in the rule | Inputs aim past every limit in a rule. A part that no input reached is named and prevents high confidence. All 8 now break (`tests/test_unreached.py`) |
| The same for limits in the old code | **True.** We tried 45 where the code caps at 45, but never 46 | One step past each number in the code is tried too |
| It is only a demo around ADempiere, and each function needs a file written by hand | **True until now** | The [connector](../connector/README.md) works on any PostgreSQL database without a setup file, with the limits listed there |
| It should live in Claude Code, not only on a website | Agreed | The same connector. Claude Code is the only agent, and Vouch never approves |

Effect on the engine trial (PostgreSQL): 278 of 317 changed rules broken, before 277. All 35 rules believed true still held
([result](../evals/results/engine-trial-postgres.json)). Two wrong rules with high confidence are now caught, and one that was caught before now holds
with high confidence. **So high confidence can still be wrong.** The trial on Oracle has not been repeated with this change yet.

## They are right, and it is still open

| What they said | What it needs |
|---|---|
| No score on rules labelled by a person | 60 labels. The most important gap |
| No user has tried it, and no before and after | A tester |
| The metric was agreed after building began | Cannot be undone. The discovery notes say so |
| No real pull request, no real AI run on the live site | A key and a token, after the labels |
| Not compared with Claude Code alone | Part of the main score |
| The agent's prompt was not tested with hostile comments | A test like the one for the rule-writing prompt |
| Vouch cannot tell a business rule from an old bug | It never will. It shows the behaviour, and a person decides if it is wanted |

## We do not agree

| What they said | Why |
|---|---|
| Replace our rule language with Python or SQL | Then text written by a model would run as code |
| Split it into several services | One developer, 5 runs a day |
| Delete the website | The person who approves is often not the one with a terminal, and approving must not be up to the agent |

# Cost and speed

Measured with real model answers. Costs are the API price of the tokens used. The calls went through Claude Code on the
developer's computer, four at a time, and the times include starting it. **The live site has not made a real AI call yet.**

## Measured

| Step | Calls or cases | Average cost | Median time | Slowest | Source |
|---|---|---|---|---|---|
| Write the rules of one function, Haiku 5.5 | 15 | $0.006 | 38 s | 116 s | `evals/results/draft.json` |
| Translate one function's imported rules, Sonnet 5.6 | 14 | $0.040 | 23 s | 44 s | the same |
| Correct one broken rule, question then agent | 12 | $0.066 | 10 s | 175 s | `evals/results/agent-trial-2.json` |
| Test a rule with up to 300 inputs | | $0, no AI | seconds | | `evals/results/engine-trial-postgres.json` |
| Test approved rules again after a code change | | $0, no AI | seconds | | |

The average correction costs far more than the usual one. 9 of 12 needed one question, and one needed 7 calls and $0.33.

## Worked out from this, not measured

| Case | AI cost |
|---|---|
| One function, no rule breaks, nothing unexplained | $0.006 |
| One function, 3 broken rules | $0.006 + 3 × $0.066 = **about $0.20** |
| The most one run can cost | **$0.50**, then it stops and says so |

**Real runs were dearer than this.** 14 functions took 21 minutes and 126 calls, worth $3.72 at API prices, or $0.27 for each function
([result](../evals/results/ai-run-2.json)). The run before took 24 minutes and $3.97 ([result](../evals/results/ai-run-1.json)), and
`invoiceOpen` alone took 15 of the 24 minutes. So the default limit of $0.50 is enough for one or two
functions, not for all. In an earlier run the limit was $0.50, and 9 calls for four functions were refused.

**The project is over its own budget.** All experiments together used about $15.30 at API prices, and the PRD allows $10. The developer agreed to the last run, knowing this. Nothing was billed,
because the calls went through a Claude plan. The app did not stop it, because every database counts only its own calls.

**Is it worth it?** The AI cost is not the question: it is cents for each function. What costs money is a person's time: writing the
setup file for a new function, and reviewing. **Neither has been measured.** One database professional estimated 3 to 6 hours to
understand a whole procedure. That is an estimate from one person, not a saving we can claim.

Hosting is free today (Render's free plan) and has a price: the site falls asleep. On 27 December the first visit
after a pause failed once, and the next took 52 seconds. A paid plan would remove that.

## What keeps it cheap and fast

| What | Effect |
|---|---|
| The cheap model writes, the stronger one corrects | Haiku's input and output cost a twentieth of Sonnet's |
| One question first, the agent only when needed | 41% cheaper and 35% faster than always using the agent, equally often right (12 cases) |
| Up to 3 broken rules of a function wait for the AI together | Tested with scripted answers: `test_broken_rules_wait_for_the_ai_together`. Not measured with real AI |
| Two functions at the same time | `jobs/worker.py` |
| The fixed part of each prompt is cached, and the agent's long first part too | 5% to 10% of the input price for what is read again |
| Results of the old program are used again for the same input | No second run |
| Testing needs no AI | Every retest is free |

## Next, in this order

1. **Less thinking when writing rules.** The slowest step, and output is most of its cost. Needs the labelled rules first,
   because a faster version only counts if the rules stay as good.
2. **The Batch API** for whole code bases that can wait. It costs half as much.
3. **A paid host** before real users. The first visit is the slowest thing a visitor sees today.

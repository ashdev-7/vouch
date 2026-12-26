# Correcting a broken rule: quality, cost and time

Measured on 27 December 2026 with `evals/agent_trial.py` and real AI answers. Every case, answer and cost is in
`evals/results/agent-trial-1.json` and `agent-trial-2.json`.

**Question.** When a rule breaks, is it better to ask the AI once, or to let it run the old program and investigate?

**Test.** Each case is a rule that holds, changed in one place so that it breaks. One case for each of 12 code units, picked
by a fixed random seed. A correction is **right** if it survives a new attack with inputs nobody has seen, and applies
to at least 90% of the inputs that the original rule applies to.

## First set

| Version | Right | True on hidden inputs | AI calls | Cost per rule | Time per rule |
|---|---|---|---|---|---|
| One question (before) | 7 of 12 | 8 of 12 | 1.1 | $0.023 | 12 s |
| Agent only, Sonnet | 7 of 12 | 11 of 12 | 3.6 | $0.099 | 53 s |
| Agent only, Haiku | 6 of 12 | 9 of 12 | 4.3 | $0.012 | 87 s |

The agent was not better on the main score, and cost four times as much. But the two failed on different rules. So we
built a third version: ask once, and start the agent only if that answer is refused or breaks later.

## Second set, without any case of the first

The third version was designed after seeing the first set, so only this set counts for it.

| Version | Right | True on hidden inputs | AI calls | Cost per rule | Time per rule |
|---|---|---|---|---|---|
| One question (before) | 8 of 12 | 9 of 12 | 1.0 | $0.023 | 12 s |
| Agent only, Sonnet | 10 of 12 | 11 of 12 | 4.0 | $0.113 | 59 s |
| One question, then the agent (now) | 10 of 12 | 12 of 12 | 2.2 | $0.066 | 38 s |

The new version was as good as the agent alone, for less money and time, because it needed the agent in 3 of 12 cases.
**The app now works this way.** Haiku was not used: it was the slowest, and right least often.

## What this does not show

- 12 cases are few. Two more right answers can be luck: in one of them (C09) the same first question simply got a
  better answer the second time.
- The maker of Vouch wrote the original rules. One changed place is easier than a rule an AI got wrong by itself.
- "Right" is strict. A true rule about a different case than the original counts as not right.
- Costs are the API price of the tokens. The calls went through Claude Code on one computer, four at a time, and the
  times include starting it.
- The other use of the agent, explaining behaviour that no rule covers, has not been measured with real AI yet.

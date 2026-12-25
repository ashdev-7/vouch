# Session 1: written reply

**Status: not finished.** This is a written answer to the invitation, not a conversation. The metric is not agreed yet.

- Form: written reply, received by 25 December 2026. No live session has taken place.
- Role, in their words: "a database professional". Exact role: to ask.
- Real user, or a mentor playing the customer: to be filled in by the developer.
- Building had already begun when this reply arrived: yes.

## What they said

**How they work today:** they read procedures line by line, trace what depends on what, read the SQL for conditions,
use comments without fully trusting them, and ask the original developers or analysts when they can.

**How they check a rule:** they compare it with the SQL, write test cases for normal, boundary and exceptional
inputs, run the original procedure and compare, look at inserts, updates, deletes and transactions, and ask a second
person to review important rules.

**What is hard:** logic spread over several procedures and triggers, outdated comments, edge cases, side effects,
and often no tests and nobody left to ask.

**Their biggest concern:**

> I wouldn't trust an AI-generated business rule just because it sounds logically correct or has supporting code
> comments. I would want executable evidence that it matches the behaviour of the original system.

## What they want, compared with what is built

| They asked for | In Vouch today |
|---|---|
| Run the original code on generated inputs and find contradictions | Built. Tried on PostgreSQL only, not on Oracle |
| Each rule linked to its SQL lines | Built. Whether those lines ran is not measured |
| Boundary and edge-case tests | Built |
| A concrete counterexample | Built, reduced to the smallest failing input |
| "Verified" kept apart from "not disproved yet" | Partly. Vouch never says "verified". It says "no break found in N inputs" |
| Human approval first | Built |
| Inserts, updates, deletes and transactions | Partly. Only the values named in a harness are compared |
| Logic spread over triggers and several procedures | Partly. Called functions run too. Triggers are not covered |

## What this does not tell us

- The answers are general. There is no real event, no time per task and no cost of a mistake.
- They did not judge the three sample rules, so there is no timing.
- They did not see or comment on the metric "false rules approved".

## Still to ask, 10 minutes

1. Tell me about the last time this happened. What was the procedure, and how long did it take?
2. When did a wrong rule or a wrong reading get through, and what did it cost?
3. Here are three rules and their code. Which would you approve? (Time each one.)
4. We want to count wrong rules approved, and time per review. Would you measure something else?
5. If you already had Claude Code with a login to the test database, would you still want this? Why?
6. Can you try it for 30 minutes on Monday?

## Update, 26 December 2026

Asked for a call. They are happy to talk, and first want to know what it is about and which questions to expect.
Later the same day: they are ready to chat in writing, but not comfortable with a call.

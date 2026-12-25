# Call with the database professional

They answered in writing on 25 December (`session-1.md`). This call finishes session 1. **Ask them to show, not tell.**
Do not explain Vouch before question 9. Write the notes the same day, without names.

| # | Ask | Fills in |
|---|---|---|
| 1 | Walk me through the last time you had to find out what old SQL does. Can you show me on any example that is not confidential? | Workflow as steps |
| 2 | How often does that happen? How long did it take that time? | Scorecard: frequency. Time per task |
| 3 | Where did the code come from, and where did your findings end up? | Data sources |
| 4 | What goes wrong most often? What did the last mistake cost? | Cost of an error |
| 5 | Which tools do you use for it: GitHub, Jira, Excel, a wiki? | Scorecard: existing system |
| 6 | Who else touches this work, and who signs off? | Approver role |
| 7 | If this were solved, what would be different next month? | Success, in their words |
| 8 | Here are three rules and their code. Which would you approve? **Time each one, do not help** | First "before" numbers |
| 9 | We want to count wrong rules approved, and seconds per rule. Is that the right measure for you? | **The agreed metric** |
| 10 | What must never happen? | Guardrails |
| 11 | Could you share 20 to 50 examples, with names removed? Public or made-up ones are fine | Data |
| 12 | If you had Claude Code and a login to the test database, would you still want this? Why? | Is the idea needed |
| 13 | When can we meet again, so that you can try it yourself? | Session 2. Scorecard: real user |

Say honestly that building has already begun. Print the rules with `python scripts/session_sheet.py`. The answers
to question 8 are in `session-1-kit.md`.

**Afterwards:** save `call-2.md`, update `scorecard.md`, and write the problem statement in one sentence.

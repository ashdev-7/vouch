# Session 1 kit

**Goal:** understand how this person checks rules today, and agree the metric. Listen more than you talk.
Do not show or describe Praman until question 8. Building began on 25 December, before this session, so the metric
is still a proposal. If this person wants a different one, change it, and write that down.

**Before:** run `python scripts/session_sheet.py`, open `.cache/session-1-sheet.html` and print it or share your
screen. Have a stopwatch. Ask if you may take notes. Tell them not to share company code, names or data.

## Questions (20 minutes)

| Min | Ask | Listen for |
|---|---|---|
| 0–5 | Tell me about the last time you had to work out what old SQL or a stored procedure really does. Take me through it step by step. | A real event, not "usually we…" |
| 5–7 | How often does that happen, and how long does it take? | Numbers they remember, not guesses you offered |
| 7–9 | How do you check that you understood it correctly? | Reading, running it, asking someone, nothing |
| 9–11 | Tell me about a time when someone got it wrong. What did it cost? | Money, days, trust |
| 11–12 | Which tools do you use for this: GitHub, Jira, Excel, something else? | Where approved rules should end up |
| 12–13 | Who signs off, and what do they need to see? | The approver role |
| 13–17 | Here are three rules and the code behind them. Which would you approve? | **Time each one. Do not help or react** |
| 17–18 | What must a tool like this never do? | Guardrails |
| 18–19 | We want to measure how many wrong rules get approved, and how long a review takes. Does that matter to you? What would you measure instead? | **The agreed metric, in their words** |
| 19–20 | Can we meet again on Monday? | A fixed time |

## Answer key: do not show it until they have answered all three

| Rule | Right answer | Why |
|---|---|---|
| A, `invoiceDiscount` | Reject | Line 29 sets today as the default, but line 67 passes on the original empty date. The discount is 0 |
| B, `paymentTermDueDate` | Reject | Line 37 counts days since the 1st, so day 10 counts as 9. With cutoff 9 it does not move |
| C, `acctBalance` | Approve | Lines 54 to 56 |

A and B were seen by running ADempiere's **PostgreSQL** versions. If asked, say that the Oracle run is still to come.

## Notes: fill in the same day, then save as `session-1.md`

- Date, length, role of the person (no name, no company):
- Building had already begun when this session took place: yes
- Real person, or a mentor playing the customer? If a mentor: "simulated customer engagement".
- Their workflow today, as steps:
- How often, and time per task:
- What goes wrong, and what it cost:
- Tools and sign-off:
- What the tool must never do:
- **Agreed metric, in their words:**
- Next meeting:

| Rule | Their answer | Seconds | Their reason |
|---|---|---|---|
| A | | | |
| B | | | |
| C | | | |

**Problem statement** (one sentence: who, what they do today, what goes wrong, what it costs):

## If nobody agrees by Saturday 14:00

Ask a mentor and send this:

> Could you play my customer for 20 minutes today and 30 on Monday? You are the lead on replacing an old Oracle
> ERP. AI has written down the old system's business rules, and you sign them off before the new system is built.
> I will ask how you check them today, and which measure matters to you. Please answer as that person would.

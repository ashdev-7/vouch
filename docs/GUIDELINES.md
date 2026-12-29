# Programme guidelines, line by line

Checked against the guidelines of 15 December 2026 on 26 December 2026, including the build plan, which is a picture.

**Proven:** the evidence exists. **Built:** the code exists and passes tests with stand-ins, but was never used for
real. **Missing:** nothing to show.

## Causes for automatic rejection

| Rule | Status |
|---|---|
| No invented or unmeasured number | Numbers in our documents link to a saved result. Checked by hand, again before submitting |
| Has an eval set | **Partly.** 40 rules are labelled by the developer and scored in two versions. At least 10 more are needed, and a second person who checks the labels |
| Not only on localhost | [Live](https://vouch-69mb.onrender.com) since 27 December. No real run on it yet |
| Developer can explain the code | **Not tested yet.** A study guide exists. Next: a recorded mock interview |
| No "Forward Deployed Engineer" as a job title | Not used as a title |
| No real personal data in the repository | Rows are made up. The secret scan found nothing on 25 December. Commits carry the author's email address |

## The 10 requirements. Missing one makes it a regular project

| # | Requirement | Status | What is still needed |
|---|---|---|---|
| 1 | Two sessions, problem statement, metric agreed before building | **Partly** | One written reply and one chat. The metric was agreed on 26 December, one day after building began, so ask the mentor how to handle that. Still needed: a second session and the problem statement |
| 2 | 50+ messy examples, cleaning documented | **Proven** | 64 real files, `DATA_CLEANING.md` |
| 3 | A system the user already uses, with auth, retries, errors | Built | A real pull request. The database professional names GitHub and Jira as their tools |
| 4 | AI with structured output | **Proven** on the developer's computer | 29 real calls, all with a usable answer (`evals/results/draft.json`). Next: the same in the app |
| 5 | 50+ labelled cases, a scoring script, 2 versions | **Partly** | 40 cases, labelled by the developer, two versions scored ([report](../evals/REPORT.md)). At least 10 more cases, and a check by a second person, are not there |
| 6 | Approval, weak evidence flagged, personal data masked | Built | A real run. Since 26 December the approver also sees what was not tested |
| 7 | Public URL, login, Docker, CI on every push | Built | CI runs on every push, all green on 26 December ([run](https://github.com/ashdev-7/vouch/actions/runs/51839362770)). The [site](https://vouch-69mb.onrender.com) is live since 27 December |
| 8 | Every AI call logged, error count | Built | Logged for real calls in the eval (`evals/results/draft.json`), not yet in the live app |
| 9 | Feedback, the change, and before and after | **Missing** | A user who tries it |
| 10 | Before and after with the user, plus handover documents | **Missing** | The timed study. README, runbook, diagram and limitations exist |

## The six gates

| Gate | Status |
|---|---|
| 1.1 Problem scores 12 or more of 16 | **13**, see `discovery/scorecard.md`. Scored after building began |
| 1.2 Baseline score saved | Saved on 29 December, much later than planned: V1 in [the report](../evals/REPORT.md) |
| 2.1 Demo to the user | **Missing** |
| 2.2 The user tries it live | **Missing** |
| 3.1 Metric moved, and logged | **Missing** |
| 3.2 Mock interview passed | **Missing.** 12 questions, recorded, before submitting |

## Submission pack

| Item | Status |
|---|---|
| Public repository with real history | Public since 26 December |
| README, running in under 10 minutes | Written. The Docker way was never run |
| Live URL and demo login | [Live](https://vouch-69mb.onrender.com) since 27 December. The demo login still has to go into the submission |
| Two-minute video | Missing. The script is written |
| One-page case study | Drafted. It waits for the real run |
| Discovery notes from every session | One written reply and one chat |
| Eval report | [Written](../evals/REPORT.md), and [every miss explained](../evals/FAILURES.md) |
| Architecture diagram | In the README |
| Runbook and limitations | Written |
| Message from the user, or a note about the mentor | Missing |

## Order of work

What removes a cause for rejection comes first, then what completes one of the 10 requirements, then points.
New features come last.

1. The three rules in the chat, then somebody who can try Vouch.
2. Push and first CI run, then the public site.
3. Real AI rules, labels, and scores for two versions or more.
4. The user tries it: before and after, one complaint fixed, metric measured again.
5. Eval report with failures, case study, video, recorded mock interview.

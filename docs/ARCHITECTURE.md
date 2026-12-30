# Architecture

## The idea

AI can write down what old code does faster than people can check it. Vouch moves the checking to the old program itself:
**the AI proposes, the original code tries to prove it wrong, a person decides.** No AI judges another AI.

## Today

```mermaid
flowchart LR
  subgraph People
    E[Engineer] --> W
    A[Approver] --> W
  end
  subgraph "Vouch: one image"
    W[Web: pages, login, approvals]
    K[Worker: extract, attack, repair, gaps]
  end
  W <--> PG[(PostgreSQL<br/>queue, rules, evidence, audit)]
  K <--> PG
  K --> AI[Claude API]
  K --> OR[(Oracle sandbox<br/>original code, made-up rows)]
  W --> GH[GitHub pull request]
```

By default one process does both jobs. With `VOUCH_WORKER=off` a copy only serves pages, so web and workers can grow
separately from the same image. **This split has been tested with several workers on one database, not on a real host.**

## What must always be true

| Promise | How the design keeps it | Check |
|---|---|---|
| No rule reaches GitHub without a person | Publishing reads only rules joined to an approval | `test_one_unit_from_start_to_pull_request` |
| A broken or untested rule cannot be approved | Allowed states are checked on the server | `test_these_rules_cannot_be_approved` |
| The sentence a person approves is exactly what was tested | Our code writes it from the check, never the AI | `tests/test_render.py` |
| Evidence belongs to the exact code that ran | Each verdict carries a fingerprint of the code, our tests, the engine and the database (`core/evidence_key.py`). If one changes, approvals become stale and cannot be published | `test_changed_code_makes_approved_rules_stale` |
| A change is followed to everything that depends on it | `core/impact.py` reads the calls, views and tables out of 66 source files. It cannot see Java code or SQL that is built while running | `test_the_map_agrees_with_the_catalogue`, `test_a_change_is_followed_through_a_view` |
| An approval ends when its evidence does | A retest runs the approved rule on new inputs, without AI. If it breaks, the approval is out of date and cannot be published | `test_a_rule_that_breaks_in_a_retest_loses_its_approval` |
| A limit inside a rule was passed by some input, or it is named | Our code follows each part of the rule through the inputs | `tests/test_unreached.py` |
| The agent in Claude Code cannot change data or approve | Read-only transactions, no superuser, no such tool. On Oracle, code that could save changes on its own is refused first | `tests/test_connector.py`, `test_connector_oracle.py`, `test_mcp.py` |
| A rule is never `SUPPORTED` where the tests could not look | Our code compares what the program reads with what the tests change | `tests/test_blind.py` |
| A job is saved by one worker only | Each claim gets a new lease number. Every save checks it | `test_a_worker_that_was_frozen_cannot_save_over_the_new_one` |
| A unit is tested by one copy at a time | Lock in PostgreSQL, freed if the process dies | `test_a_unit_is_tested_by_one_copy_at_a_time` |
| A crash loses no finished work | Every step is saved and can be repeated | `test_a_lost_job_continues_and_the_ai_is_not_asked_again` |
| A second click makes no second run or pull request | A key for each start, a lock on the run while publishing | `test_starting_twice_makes_one_run` |

The two promises about workers were **not** true until 26 December. A review found that a frozen worker saved every rule
twice. The test above failed first and passes now. It matters because an ordinary redeploy runs two copies for a moment.

## Decisions a reviewer will ask about

| Decision | Why | When we would change it |
|---|---|---|
| PostgreSQL as the queue, no Redis or Temporal | One system to run, back up and secure. A job and its results are saved in the same place | Many more jobs, or workflows that last days |
| A lease number, not only a heartbeat | A heartbeat cannot tell a slow worker from a dead one | |
| One image, one repository | One developer, one release | Separate teams |
| The old program is the judge | An AI judge can share the mistake of the AI that wrote the rule | Code that cannot be run |
| Warn about gaps in the tests instead of hiding them | A passed test says nothing about a branch that never ran | Measured branch coverage from Oracle, which would replace part of the search |
| Made-up rows, never customer data | A leak is impossible if the data was never there | A customer who allows masked copies |
| GitHub pull request as the output | Review, history and undo already exist there | A customer who works in Jira |

## Before a real customer uses it

"No chance of error" cannot be promised by any system. The aim is that **an error is stopped, seen and undone**.

| Step | Status |
|---|---|
| Runs safely with two copies | Done, tested on one computer |
| Known security problems in packages stop the build | In CI from the next push |
| Live site, and one real run from start to pull request | The site is live. **The run is missing.** Needs the AI key and the rulebook repository |
| Database backups, and a restore that was tried | `scripts/backup.sh` saves and proves a restore. **Missing:** a schedule. Render's free database is deleted after 30 days, so a paid one is needed |
| Alerts to a person: failed runs, error rate, spending, a waiting queue | Built. They go to a webhook such as Slack once `ALERT_WEBHOOK_URL` is set. No real one is connected yet |
| Quality check before a new prompt or model goes live | **Missing.** Needs the labelled rules |
| Company login, one account for each person | **Missing.** Two demo accounts today |
| Oracle in the customer's own network | **Missing.** The worker needs only outgoing connections, so it can run there |
| Triggers and logic spread over packages | **Missing.** The largest functional gap. A database professional named it as a risk |
| Load test with several processes | `load/`, on GitHub. No saved result yet |
| A new function in minutes, not by hand | Partly. The connector needs no file but does not change rows. On the website each one needs a harness file. The search for gaps already lists what the file must cover, so drafting it is the next step |

**Proposed targets, not results:** 99.5% of page requests succeed in a month, 95% of runs finish without help, no rule is
ever published without approval, and a restore takes under an hour.

## How we will show the saved effort

Reading by hand takes "3 to 6 hours" for a moderately complex procedure. That is one professional's estimate
(`discovery/session-1.md`), and covers the whole job, not one rule. We will claim a saving only after the timed study:
the same person judges one set of rules by reading and one with Vouch. We count wrong rules approved, right rules
rejected and seconds per rule.

## What others do

| Source | What it says | Here |
|---|---|---|
| [Xebia, on core systems and AI agents](https://xebia.com/articles/is-your-core-systems-ready-for-ai-agents-five-questions-to-ask-before-you-mod/) | "Faster coding moves the bottleneck to verification." Specifications should be validated against production behaviour | Vouch does that for one rule at a time, in a sandbox |
| [VeriMig](https://arxiv.org/abs/2612.04670) (abstract read) | With a plain prompt, 40.2% of translations compiled and passed the lint, yet disagreed with the reference. It had no original server to run | Vouch runs the original |
| [AgentModernize](https://arxiv.org/html/2605.17535v1) | Its test answers come from its own specification, "not from the legacy code directly" | Our answers come from the legacy code |
| [SQL Authority](https://blog.sqlauthority.com/2026/08/06/nine-unusual-ways-my-clients-use-ai-with-sql-server/) | About 800 packages. People checked every rule against real data. Eleven weeks for the inventory | The step Vouch wants to shorten |
| [Queue with leases in PostgreSQL](https://blog.master.dev/?p=10923) | Among the search results that led to the lease number. Only its summary was read | `jobs/queue.py` |

None of the pages we read runs the original program to disprove each rule before a person approves it. We read four
in full or in part, so this is **not** proof that nobody does it.

# Guardrails, speed and cost, hardening, observability, reliability

What exists, where it is, and the test that checks it. **Not proven** means that there is no evidence yet.

## Guardrails and human in the loop

| What | Code | Check |
|---|---|---|
| A person approves every rule. Nothing reaches GitHub without it | `app/web/review.py`, `github/publish.py` | `test_app.py`: `test_one_unit_from_start_to_pull_request` |
| Broken rules cannot be approved | `app/web/review.py` | `test_these_rules_cannot_be_approved` |
| Every verdict except `SUPPORTED_WITHIN_TESTED_DOMAIN` needs an extra confirmation | `core/confidence.py` | `test_a_weak_rule_needs_the_tick` |
| What was not tested is found by a program, shown, confirmed by the approver and written in the pull request | `core/blind.py` | `test_nothing_is_left_unexplained`, `test_what_was_not_tested_is_shown_and_must_be_confirmed` |
| A rule with such a gap is never `SUPPORTED` | `core/confidence.py` | `test_what_was_not_tested_is_shown_and_must_be_confirmed` |
| Every request to the AI counts against the budget, one that timed out at its highest possible cost | `ai/client.py` | `test_a_timeout_counts_against_the_budget` |
| Text from an AI cannot add links, images or mentions to a pull request | `github/files.py`, `core/language.py` | `test_a_text_value_cannot_write_markdown` |
| The AI's answer must fit a schema, then our own parser | `ai/client.py`, `core/language.py` | `test_ai.py`: `test_a_bad_answer_is_asked_for_once_more` |
| The AI cannot act on its own. The agent may only ask us to run the old program with values for variables that a person declared, at most 5 inputs in each of 6 turns. It never writes SQL | `ai/investigate.py` | `test_values_that_are_not_allowed_never_reach_the_database`, `test_it_stops_after_the_last_turn` |
| The agent does not judge itself. Its answer must fit every known result, then the normal attack tests it | `ai/investigate.py`, `jobs/steps.py` | `test_an_answer_that_a_known_result_contradicts_is_sent_back`, `test_behaviour_without_a_rule_is_explained_tested_and_shown` |
| Every step of the agent is saved and shown to the reviewer | `jobs/steps.py`, `review.html` | the same test |
| No tools of the AI service are switched on, and code cannot close its own tag in the prompt | `ai/extract.py` | `test_code_cannot_close_its_own_tag` |
| An approver or auditor can download who did what and when, safe to open in a spreadsheet | `app/web/ops.py` | `test_the_audit_trail_can_be_downloaded_and_is_safe_in_a_spreadsheet` |
| Personal data and secrets are masked in logs | `app/logs.py` | `test_logs_and_config.py`: `test_secrets_are_masked` |
| Instructions hidden in code comments are not followed | `ai/prompts/extract-v3.txt` | 10 of 10 resisted on 31 December with `claude-sonnet-5-6`, by the automatic checks. The answers of 26 December, with another model, were also read by a person (`evals/results/hostile-comments.json`) |
| Believable but false comments are not believed | `evals/false_comments.py` | 0 of 24 answers repeated the false claim: 21 stated the truth, 3 gave no rule for the tested input (`evals/results/false-comments.json`) |

**Limits of these tests:** the 10 open attacks ran once each. The false comments are 8 cases, 3 times each, with one
model, and were written by the maker of Vouch. "No rule" is not a success:
for `currencyConvert` the AI gave none, but it also gave none without the false comment. Both tests were
repeated on 31 December, after the model and the prompt changed. Before that, 18 stated the truth and 6 gave no rule.

## Speed and cost

| What | Code |
|---|---|
| Sonnet 5.6 writes the rules. On the same prompt it wrote more testable rules than Haiku 5.5 (150 and 134), fewer of them wrong (15 and 22, without 6 that broke only where PostgreSQL differs from Oracle), in half the time, for $0.05 a function and not $0.01 | `ai/extract.py`, measured once in `evals/results/extraction-models.json` |
| A surviving rule faces thousands more tests, because one takes about a millisecond. All values of a test go to PostgreSQL in one message | `core/deep.py`, `postgres/sandbox.py` |
| Then the same facts are stored in another way, such as one amount in two allocations. The rule must still be right. If not, the approver sees the example | `core/retell.py` |
| One cheap question first, the agent only if that fails. 41% cheaper and 35% faster than the agent alone, equally often right on 12 cases | `ai/investigate.py`: `correct`, measured in [OPTIMISATION.md](../evals/OPTIMISATION.md) |
| The long part of the agent's message is cached between turns | `ai/client.py` |
| A second call waits if both together could pass the budget | `ai/client.py`: `test_a_second_call_waits_until_it_is_known_what_the_first_one_cost` |
| The fixed part of the prompt is cached | `ai/client.py` |
| A database result is used again for the same input | `jobs/evidence.py` |
| Two functions are worked on at the same time, and up to 3 broken rules in each | `jobs/worker.py`, `jobs/steps.py`: `test_broken_rules_wait_for_the_ai_together` |
| Spending limits per run, per day and for the project | `ai/client.py`: `test_the_budget_stops_the_next_call` |

**Not proven:** writing and translating rules has no before and after comparison yet. It needs the labelled rules. Starting point, from 29 real calls (`evals/results/draft.json`):

| Step | Model | Median time | Slowest | Cost per call at API prices |
|---|---|---|---|---|
| Write rules from code | `claude-haiku-5-5` | 38.4 s | 116.2 s | $0.0061 |
| Translate imported rules | `claude-sonnet-5-6` | 22.6 s | 44.0 s | $0.0396 |

The calls went through Claude Code, four at a time, so the times include starting it.

## Production hardening

| What | Code | Check |
|---|---|---|
| Argon2 passwords, a lock after failed logins, signed cookies, roles, CSRF tokens, request limits | `app/auth.py` | `test_login_lock`, `test_changes_need_a_token`, `test_who_may_decide_and_only_once` |
| Strict security headers | `app/main.py` | `test_pages_need_a_login_and_send_safe_headers` |
| Public mode does not start with a missing or weak secret | `app/config.py` | `test_weak_public_settings_do_not_start` |
| Every name that is written into an Oracle statement is checked first | `oracle/sql.py` | `tests/test_oracle_sql.py` |
| The database user has only the rights it needs | `scripts/create_oracle_users.py` | `evals/oracle_check.py`, in CI |
| Docker image, run by a user without admin rights. CI with a real Oracle and a secret scan | `Dockerfile`, `.github/workflows/ci.yml` | Every push |
| Signing out ends a session everywhere. The login lock cannot be dodged with a made-up address. Large forms are refused before they are read | `app/auth.py`, `app/main.py` | `tests/test_hostile.py` |
| A finished check is read once for Home, the public pages are built once, and browsers keep our files until they change | `app/web/home.py`, `app/web/pages.py` | `tests/test_load.py` |
| With more than 100 pages waiting, a new visitor is told at once to try again, and the health check still answers | `app/main.py` | `test_when_too_busy_it_says_so_at_once_and_recovers` |
| JMeter opens the site as 100, 1,000 and 3,000 people, 7 of 10 as visitors, each reading 3 to 7 seconds per page. It runs on GitHub, never on the live site | `load/`, `.github/workflows/load.yml` | 1,000 people with 3 processes: 0 of 13,479 pages failed, 95% within 97 ms ([run](https://github.com/ashdev-7/vouch/actions/runs/52955232836), [all four](STATUS.md)) |
| SonarQube reads the code on every push, with test coverage | `scripts/code_report.sh` | 0 bugs, 88.6% coverage, 2 security findings, 15 before ([CI run](https://github.com/ashdev-7/vouch/actions/runs/52946358041)) |
| The container is started in CI within the memory and processor limits of the free Render plan | `scripts/check_container.sh` | 53 s to the first page, 156 of 512 MB ([CI run](https://github.com/ashdev-7/vouch/actions/runs/51988850951)) |
| A backup is restored into a new database and every table is compared | `scripts/backup.sh` | In CI: 18 tables and 48 rows came back the same ([CI run](https://github.com/ashdev-7/vouch/actions/runs/51997256606)) |

The site is live at https://vouch-69mb.onrender.com since 27 December. **Not proven:** a real AI run on it, and how many
users the free plan (a tenth of a processor) can take. Nobody runs the backup on a schedule yet, and Render's free database is deleted after 30 days.

## Observability

| What | Code | Check |
|---|---|---|
| Every AI call: time, tokens, cost, status, prompt version. Failures too | `ai/client.py` | `test_a_good_answer_is_logged_with_its_cost`, `test_failures_are_logged` |
| One JSON line per event, with a request id | `app/logs.py`, `app/main.py` | `test_errors_are_masked_in_json` |
| System health page: errors, cost, median and 95th percentile time, queue, last 50 events | `app/web/ops.py` | |
| Audit trail of logins, decisions and publishing | `app/db.py` | |
| Alerts: failed units, failing AI calls, 80% of a budget, a stuck queue, test data that could not be restored. Shown on the system health page, and sent once a day each to Slack or another webhook if one is set | `jobs/alerts.py` | `test_each_problem_is_found`, `test_a_problem_is_sent_once_a_day_and_again_after_a_failed_attempt` |

**Not proven:** the page has shown only made-up AI calls so far.

## Reliability

| When this fails | This happens | Check |
|---|---|---|
| A frozen worker wakes up after another took its job | Nothing it does is saved | `test_a_worker_that_was_frozen_cannot_save_over_the_new_one` |
| Two copies run at once, as in a redeploy | One waits for the other to finish with a unit | `test_a_unit_is_tested_by_one_copy_at_a_time` |
| The app restarts during a run | The work continues, and the AI is not asked again | `test_a_lost_job_continues_and_the_ai_is_not_asked_again` |
| A database call hangs | It stops after 5 seconds, and the connection is replaced | `test_oracle.py`, in CI on a real Oracle |
| The AI service keeps failing | After 5 failures in a row, calls stop for 5 minutes, in every copy of the app | `test_after_five_failures_in_a_row_the_ai_is_left_alone_for_a_while` |
| GitHub is down | Three tries. Approvals stay saved | `test_github.py`: `test_it_gives_up_after_three_tries` |
| The start button is pressed twice | One run | `test_starting_twice_makes_one_run` |
| Two people decide at once | The first one counts | `test_who_may_decide_and_only_once` |
| No test database is set up | Saved results can still be reviewed | `test_replay_mode_shows_results_but_starts_nothing` |

A real failure of this kind was found by the first Oracle run and fixed on 26 December (`docs/DECISIONS.md`).

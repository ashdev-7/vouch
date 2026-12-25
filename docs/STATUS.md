# Status

**Friday 25 December 2026, night.** The developer lifted the "no product code before session 1" rule, so the product
is built ahead of the schedule. On 26 December it ran on a real Oracle for the first time
([CI run](https://github.com/ashdev-7/vouch/actions/runs/51838323386)), and with real AI answers on the developer's computer (`evals/results/draft.json`).

## Built

| What | Evidence | Still missing |
|---|---|---|
| `core/`: language, sentences, inputs, judging, gaps, confidence | `tests/test_language.py`, `test_render.py`, `test_judge.py` | |
| Oracle sandbox and preflight | Error sorting in `tests/test_oracle.py` | In the [CI run](https://github.com/ashdev-7/vouch/actions/runs/51838323386) golden, reset, rights and engine trial steps passed. The Oracle tests failed on a slow call; the fix has not run on Oracle yet |
| AI extraction and repair, with a budget and a log | `tests/test_ai.py`, with made-up answers | A real call |
| Import of rules from Anthropic's plugin | `tests/test_claims.py`, with a real file of 19 rules | A real AI translation |
| Queue and worker: resume, cancel, no double work | `tests/test_app.py` | |
| Site: login, runs, review, operations, study | `tests/test_app.py`, and opened in a browser | The study page needs labelled rules |
| GitHub pull request | `tests/test_app.py` and `test_github.py`, against a fake GitHub | A real pull request |
| Replay of a recorded run | `tests/test_app.py` | A run to record |
| Eval tools | `tests/test_eval_sets.py` | 60 labelled rules |
| CI, Docker, Compose, Render | CI and the Docker build ran ([CI run](https://github.com/ashdev-7/vouch/actions/runs/51838323386)) | All jobs green, Compose, Render |

**On PostgreSQL, not Oracle:** golden inputs 5 of 5 and golden rules 7 of 7 (`evals/results/golden-postgres.json`).
In the engine trial, 27 of 27 rules believed true held, and 157 of 176 changed rules were broken
(`evals/results/engine-trial-postgres.json`). The other 19 were read one by one and still mean something true. The
author of the engine wrote these rules, so this is not Vouch's accuracy.

## Next

`docs/GUIDELINES.md` holds every programme requirement, its true status and the order of work. It decides what comes
next. No new features before every cause for rejection is gone.

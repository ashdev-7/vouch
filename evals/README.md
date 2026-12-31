# Evals

Every number in our documents comes from a file in `results/`. Nothing there is edited by hand, except where the file itself
says so in a note.

| Question | Script | Result | Read this first |
|---|---|---|---|
| **How often is Vouch right about rules it has never seen?** | `run_versions.py` | 0 of 22 wrong rules called supported, 13 of 22 disproved, 0 of 28 false alarms, the same on PostgreSQL and Oracle, [report](REPORT.md) | The first, blind scores were 0, 12 and 3 ([why they changed](FAILURES.md)). 50 labels by the developer, not checked by anyone else. Two of four versions are scored, and 20 changed rules are not labelled |
| How often is an AI's rule wrong in practice? | `ai_run.py` | 12 of 158, and in the runs before 11 of 84 and 10 of 76, [all of them](AI_RUN.md) | Three runs, on PostgreSQL. Repeating the test needs no AI |
| Is an agent better than one question at correcting rules? | `agent_trial.py` | [OPTIMISATION.md](OPTIMISATION.md) | 2 sets of 12. The design was judged on the second set only |
| Does the AI follow instructions hidden in code? | `hostile.py` | 0 of 10, [file](results/hostile-comments.json) | Each ran once |
| Does the AI believe false comments? | `false_comments.py` | 0 of 24, [file](results/false-comments.json) | 6 of the 24 gave no rule, which is not a success |
| Does the engine break changed rules? | `engine_trial.py` | 254 of 317 disproved, 45 not enough evidence, 18 supported and still true, [file](results/engine-trial-postgres.json) | A development test. We improved the engine with it. On Oracle 254, 43 and 20, and **one of the 20 is wrong** ([which one](FAILURES.md)). It is fixed, and the Oracle file is from before that, [file](results/engine-trial-oracle.json) |
| Does it support wrong rules it was not improved with? | `held_out.py` | 0 of 19, all disproved, [file](results/held-out-postgres.json) | Written by us, so not independent |
| Does the loop work outside ADempiere? | `connector_trial.py` | All 3 false comments found, [file](results/connector-shop-1.json) | One run, one small function, made by us |
| Do known answers come out right on Oracle? | `golden.py` | 6 of 6 inputs, 9 of 9 rules, [file](results/golden-oracle.json) | |
| Do Oracle and PostgreSQL agree? | `compare_databases.py` | 5,283 of 5,287 inputs, [CI run](https://github.com/ashdev-7/vouch/actions/runs/52935020254) | Not reached by these inputs: a currency without 2 decimals, where `invoiceOpen` differs. The live site names the known differences |

## The main set

| Step | Rule we follow |
|---|---|
| 50 rules written by AI | From our own AI and from Anthropic's plugin, chosen with a fixed random seed (`collect.py`) |
| Labels | The developer, who is not an SQL expert. An AI helped to word the notes. **No verdict of Vouch is seen before labelling** ([how](LABELLING.md)) |
| 20 changed rules | Made by a program from rules labelled true |
| Versions | Plain Claude Code, a strong model that only reads, our engine without aiming, our engine |

The reading version uses the stronger model on purpose. Beating a weak one would prove little.

## Run them

`agent_trial.py`, `connector_trial.py`, `hostile.py`, `false_comments.py` and `draft.py` call a real model. The others need no AI. Each script
says at its top which settings it needs.

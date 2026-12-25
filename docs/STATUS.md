# Status

**Friday 25 December 2026, night.** Setup and spikes. Product code starts after session 1.

## Done

| What | Evidence |
|---|---|
| Push block for Claude, tested | `tests/test_push_block.py` |
| ADempiere imported at the pinned commit, 64 files profiled | `docs/DATA_CLEANING.md` |
| Schema and migration runner on PostgreSQL 16 | `tests/test_migrations.py` |
| Catalogue, 15 harnesses, Oracle sandbox builder (builder not run on Oracle) | `catalog/`, `scripts/build_sandbox.py --dry-run` |
| Golden inputs 5 of 5 and golden rules as listed, **on PostgreSQL** | `spikes/results/golden-postgres.json` |
| Engine trial **on PostgreSQL** | `spikes/results/mutation-trial.json` |
| Eval sets: 40 language cases, 10 hostile comments | `evals/` |
| CI, Docker, Compose and Render files (none run yet) | `.github/workflows/ci.yml` |

**Engine trial:** 27 rules believed true all held. Of 176 automatic changes to them, 155 were broken. The other 21
were read one by one: 2 are real misses (the tolerance decision in `DECISIONS.md`), 19 still mean something true.
This is a check of the engine by its author, not the eval. Do not quote it as Praman's accuracy.

## Not done, and why

| What | Waiting for |
|---|---|
| Any run on Oracle | The first push (CI) or Docker or the cloud account |
| 50 resets of `nextidfunc` | Oracle |
| One AI extraction | `PRAMAN_LLM_KEY` |
| Session 1 and the agreed metric | A person |

## Saturday, in order

1. Push. Read the `oracle` job in CI. Explain every difference before changing a test.
2. Session 1 with `docs/discovery/session-1-kit.md`.
3. `python spikes/extract_once.py invoiceDiscount --db oracle`: one AI rule through the whole loop.
4. **14:00, go or no-go:** units 1 to 6 on Oracle, 50 of 50 resets, one AI rule through the loop.
5. Then `core/`, starting from `spikes/rule_language.py` and `spikes/attack.py`.

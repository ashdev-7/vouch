# Runbook

Covers setup only. Running the app is added when the app exists.

## Local setup without Oracle

```bash
uv sync --no-install-project
uv run --no-sync python scripts/fetch_adempiere.py --postgres
uv run --no-sync python scripts/profile_sources.py
uv run --no-sync pytest -q
```

On Windows keep the environment out of OneDrive: `UV_PROJECT_ENVIRONMENT=C:/Users/<you>/.venvs/praman`.

## Oracle, any database

| Step | Command | Needs |
|---|---|---|
| 1 Create users, once | `python scripts/create_oracle_users.py` | All `ORACLE_` values from `.env.example` |
| 2 Build the sandbox | `python scripts/build_sandbox.py` | `ORACLE_DSN`, `ORACLE_OWNER_PASSWORD` |
| 3 Golden cases | `python spikes/run_golden.py oracle` | `ORACLE_DSN`, `ORACLE_PASSWORD` |
| 4 Language, resets, rights | `python spikes/oracle_check.py` | Same as 3 |

Step 2 drops and rebuilds everything in `PRAMAN_OWNER`, and refuses to run as any other user. CI runs all four
steps on every push, so the first push gives the first Oracle results. They are saved as the `oracle-results` artifact.

**Cloud:** the admin user is `ADMIN`, not `SYSTEM`. Use the TLS connection string without a wallet and allow the
host's addresses. The database stops after 7 idle days.

## If something fails

| Message | Do this |
|---|---|
| `The sandbox has errors` | The list shows object, line and Oracle error. A missing table means `tables` in a harness is incomplete |
| `differs from another harness` | Two harness files describe the same row. Give one its own key |
| Preflight says `result: None` | Old code hides errors. Call the function by hand and look for a missing row or object |
| `Blocked: only the developer pushes` | Correct for Claude. Push from your own terminal |

## Dates to remember

- Render's free PostgreSQL expires 30 days after it is created, and is deleted 14 days later.
- Render's free web service sleeps after 15 minutes and takes about a minute to wake. Open it before a demo.

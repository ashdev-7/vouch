# Runbook

## Start it

| Way | Command | Needs |
|---|---|---|
| Quick, tests on PostgreSQL | `docker compose --profile quick up --build` | Docker |
| Full, with Oracle | `docker compose --profile full up --build` | Docker, `.env` from `.env.example` |
| Pages only, without Docker | `python scripts/dev_server.py` | PostgreSQL, `DATABASE_URL`, `TRIAL_POSTGRES_URL` |

Then open http://localhost:8000. For the quick way the logins are `engineer` / `engineer-local` and
`approver` / `approver-local`. Pages only prints new passwords at each start. The full way uses the passwords in `.env`.

On Windows keep the Python environment out of OneDrive: `UV_PROJECT_ENVIRONMENT=C:/Users/<you>/.venvs/vouch`.

## Put the site on Render

1. In Render choose New, then Blueprint, and pick the repository. `render.yaml` asks for nothing.
2. The two demo passwords are made by Render. Find them under the web service, Environment.
3. Later add `VOUCH_LLM_KEY` there for new AI runs, and the two `GITHUB_...` values for publishing.

The test database is inside the web service and is rebuilt at every start, so it needs no setup and holds nothing to lose.

## Use a cloud Oracle instead (optional, needs a credit card)

1. Create an Always Free Autonomous Database. Allow access from the host's addresses and turn off "require mTLS".
2. Set `ORACLE_DSN` to the TLS connection string, and `ORACLE_ADMIN_USER=ADMIN`.
3. Run `python scripts/create_oracle_users.py`, then `python scripts/build_sandbox.py`.
4. Run `python evals/golden.py oracle` and `python evals/oracle_check.py`.
5. Give the site only `ORACLE_DSN`, `ORACLE_USER=VOUCH_RUN` and `ORACLE_PASSWORD`. Never the other passwords.

`build_sandbox.py` drops and rebuilds everything in `VOUCH_OWNER`. It refuses to run as any other user.

## Set up publishing

1. Create the repository `vouch-rulebook` with a README, because an empty repository has no branch to start from.
2. Create a fine-grained token for that repository only, with read and write for contents and pull requests.
3. Set `GITHUB_TOKEN` and `GITHUB_RULEBOOK_REPO=<you>/vouch-rulebook`.

## Record a run for replay

`python scripts/record_run.py save <run id> "<where it ran>"`, then commit `evals/recorded/run.json.gz`.

## Alerts and backups

- Set `ALERT_WEBHOOK_URL` to a Slack incoming webhook. Each problem is sent once a day. `/ops` shows the open ones.
- `scripts/backup.sh save <file>` saves the app's database. `backup.sh check <file>` restores it into a new database on
  `CHECK_SERVER` and compares every table. Keep the file private: it holds password hashes.

## If something fails

Every error page shows a reference. Search the logs for it as `request_id`.

| Message | Do this |
|---|---|
| `Vouch cannot start: ...` | Set the named variables. Values are never printed |
| Not usable: does not compile | Run `build_sandbox.py`. It lists object, line and Oracle error |
| Not usable: the normal case gave ... | Old code hides errors. Call the function by hand and look for a missing row or object |
| The test database is waking up | Start the cloud database in the Oracle console. A run waits 5 minutes for it |
| Stopped: the test data could not be restored | Run `build_sandbox.py`, then start the run again |
| AI budget used up | See the System health page. Limits are `AI_BUDGET_*` |
| GitHub refused the token | Create a new token. Approvals are kept, so press publish again |
| `Blocked: only the developer pushes` | Correct for Claude. Push from your own terminal |

## Dates to remember

- Render's free PostgreSQL expires 30 days after it is created, and is deleted 14 days later.
- Render's free web service sleeps after 15 minutes and takes about a minute to wake. Open it before a demo.
- The free Oracle database stops after 7 idle days.

# Vouch

[![CI](https://github.com/ashdev-7/vouch/actions/workflows/ci.yml/badge.svg)](https://github.com/ashdev-7/vouch/actions/workflows/ci.yml)

Companies that replace old software let AI read the old code and write down its business rules. Some of those rules
are wrong, and reading them does not show it. **Vouch tests each rule against the original program**, shows one
input where they disagree, and lets a person approve or reject it. Approved rules go into a GitHub pull request.

> **Status, 27 December 2026:** the test engine passes its checks on a real Oracle database in CI, and the AI steps have
> run with real answers on the developer's computer. The [public site](https://vouch-69mb.onrender.com) opens, but no run has
> been made on it. There is no eval score and no result with a user yet. See [docs/STATUS.md](docs/STATUS.md).

## Try it

```bash
docker compose --profile quick up --build
```

Open http://localhost:8000 and sign in as `approver` with `approver-local`. No keys are needed. **No recorded
run has been saved yet, so the list of runs is empty for now.** The first one follows after the rules are labelled,
because it would show the answers. A new run needs an AI key. Tests use a small PostgreSQL inside the container, with
ADempiere's PostgreSQL version of the functions. To test on Oracle, see the [runbook](docs/RUNBOOK.md).

The first page is a dashboard: what needs a decision, which approvals are out of date, and whether the system is well.

## How it works

```mermaid
flowchart LR
  B[Browser] --> W[FastAPI app: pages, API, worker thread]
  W --> PG[(PostgreSQL: rules, evidence, logs)]
  W --> OR[(Test database: Oracle, or PostgreSQL on the public site)]
  W --> LLM[Claude API]
  W --> GH[GitHub API]
```

1. Rules come from our AI, which reads one PL/SQL function, or from Claude Code's `code-modernization` plugin.
2. Each rule becomes an exact check. For imported rules, the AI that does this never sees the code, so it
   cannot quietly correct a wrong rule. Our code turns it into an English sentence. The AI never writes the sentence you approve.
3. Vouch makes up to 300 inputs that aim at the rule's condition and its limits, runs the old code and compares.
   It also lists what the code reads but the tests never change. Such a rule never gets high confidence.
4. A broken rule is shown with its smallest failing input, and the AI gets two tries to correct it. If one question is not
   enough, an agent chooses its own experiments on the old program first. It also looks into behaviour that no rule
   explains. Its answers are attacked like any other rule, and the reviewer sees every step ([measured](evals/OPTIMISATION.md)).
5. A person decides. Broken and untested rules cannot be approved.
6. When code changes, a map read from the source shows everything that depends on it. The approved rules behind it are
   out of date until they are tested and approved again. That test needs no AI.

## Work on it

Needs [uv](https://docs.astral.sh/uv/) and PostgreSQL 16.

```bash
uv sync --no-install-project
uv run --no-sync python scripts/fetch_adempiere.py --postgres
DATABASE_URL=postgresql://... uv run --no-sync pytest -q
```

| Folder | Holds |
|---|---|
| `core/` | The rule language, input generation, judging. No network |
| `oracle/` | One attempt against the old program, and undoing it |
| `postgres/` | The same on ADempiere's PostgreSQL version, where there is no Oracle |
| `ai/` `jobs/` `github/` | Model calls, the queue and its steps, the pull request |
| `app/` | Pages, login, settings, logs |
| `catalog/` | The 15 code units and what may change in each |
| `evals/` | Datasets, scoring and saved results |

## Documents

[Requirements](docs/PRD.md) · [Architecture](docs/ARCHITECTURE.md) · [Guardrails, cost, hardening, observability and reliability](docs/ENGINEERING.md) · [Status](docs/STATUS.md) · [Decisions](docs/DECISIONS.md) ·
[Data cleaning](docs/DATA_CLEANING.md) · [Runbook](docs/RUNBOOK.md) · [Limitations](docs/LIMITATIONS.md)

## Credit

The code under test is [ADempiere](https://github.com/adempiere/adempiere), GPL v2. Its files are downloaded at a
pinned commit and are not part of this repository.

# Praman

Praman tests business rules that an AI wrote about old code against the **original program**. It looks for one input
where the rule and the code disagree, and shows the evidence to a person who approves or rejects the rule.

> **Status, 25 December 2026:** setup and experiments. There is no app yet. See [docs/STATUS.md](docs/STATUS.md).

```mermaid
flowchart LR
  B[Browser] --> W[FastAPI app: pages, API, worker thread]
  W --> PG[(PostgreSQL: rules, evidence, logs)]
  W --> OR[(Oracle: sandbox schema)]
  W --> LLM[Claude API]
  W --> GH[GitHub API]
```

## Try what exists

Needs [uv](https://docs.astral.sh/uv/).

```bash
uv sync --no-install-project
uv run --no-sync python scripts/fetch_adempiere.py
uv run --no-sync pytest -q
```

## Documents

[Requirements](docs/PRD.md) · [Status](docs/STATUS.md) · [Decisions](docs/DECISIONS.md) ·
[Data cleaning](docs/DATA_CLEANING.md) · [Runbook](docs/RUNBOOK.md) · [Limitations](docs/LIMITATIONS.md)

## Credit

The code under test is [ADempiere](https://github.com/adempiere/adempiere), GPL v2. Its files are downloaded at a
pinned commit and are not part of this repository.

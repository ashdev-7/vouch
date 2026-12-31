# Vouch

[![CI](https://github.com/ashdev-7/vouch/actions/workflows/ci.yml/badge.svg)](https://github.com/ashdev-7/vouch/actions/workflows/ci.yml)

**AI reads old code and writes down its business rules. Vouch runs the old code to find out which of those rules are wrong.**

[Live site](https://vouch-69mb.onrender.com) (free host: the first visit can take a minute) ·
[Use it in Claude Code](connector/README.md) · [Architecture](docs/ARCHITECTURE.md) · [The AI and its agent](ai/README.md) · [Evals](evals/README.md) · [Cost and speed](docs/COST_AND_SPEED.md)

> **Status, 29 December 2026.** Built and live. The agent is [measured](evals/OPTIMISATION.md) on 24 made cases. **Still open:** labels
> checked by a second person, a run with real AI on the live site, and a result with a user. [Full status](docs/STATUS.md)

![The first page: a rule that sounds right, 20 recorded tests that agree, and test 21 that does not](docs/images/game.png)

*The first page. You bet on three real AI rules, then their recorded tests are replayed.*

![The review page: the rule as When and Then, what broke its first version, what our tests showed, and the decision beside it](docs/images/review.png)

*The review page, with a rule from a real run. The AI had it wrong at first, and the old program showed it.*

## The problem in one example

Companies that replace old software let AI read the old code first. This rule about ADempiere's `invoiceDiscount` sounds right, and
the code even contains a line that sets today as the default:

| | Discount on an invoice of 1,000 |
|---|---|
| **The rule:** "If no payment date is given, today is used" | 20.00 |
| **The old program,** run with an empty payment date | **0.00** |

The code sets the default, then passes on the original empty date. Reading does not show it, running does. Vouch found
it with its 18th input ([result](evals/results/golden-postgres.json)). Built into the new system, this rule would give wrong discounts.

## Is this a real problem?

Teams that replace old systems say the check is needed, and it is mostly done by people reading:

- **Xebia** used AI to write down 25 years of undocumented logic for a bank, and says that missing even a small piece "could introduce
  migration defects, compliance issues, operational disruption, or costly rework" ([customer story](https://xebia.com/customer-stories/global-bank-reduces-analysis-effort-by-70-using-ai-enabled-legacy-modernization/)).
  A Xebia article of 23 December 2026 asks teams to "validate those specifications against production behavior" ([article](https://xebia.com/articles/is-your-core-systems-ready-for-ai-agents-five-questions-to-ask-before-you-mod/)).
- **AWS** says an expert "must review, validate, and adapt" AI-written specifications before any code is generated from them ([guide](https://aws.amazon.com/blogs/migration-and-modernization/reimagining-mainframe-applications-with-aws-transform-and-claude-code/)).
- **In our own check,** the old program contradicted 12 of the 158 AI-written rules that could be tested. Another 17 could not be tested
  ([run](evals/AI_RUN.md)).

We read these sources after building had begun. No team has used Vouch on its own system yet, so its value there is not proven.

## How it works

```mermaid
flowchart LR
  code[Old PL/SQL code] --> write["AI writes rules<br/>as exact checks"]
  plugin["Rules from Anthropic's<br/>modernization plugin"] --> translate["AI turns them into checks,<br/>without seeing the code"]
  write --> attack
  translate --> attack{{"Attack: 300 aimed inputs, then<br/>thousands more if the rule survives"}}
  attack -->|broken| agent["AI corrects it. If one question<br/>is not enough, an agent runs<br/>its own experiments"]
  agent --> attack
  attack -->|held| gaps{{"Any behaviour that<br/>no rule covers?"}}
  gaps -->|yes| agent
  attack -->|held| person(["A person decides"])
  person -->|approved| pr[GitHub pull request]

  classDef ai fill:#ede9fe,stroke:#7c3aed,color:#1e1b4b
  classDef rule fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e
  classDef person fill:#fef3c7,stroke:#d97706,color:#1c1917
  class write,translate,agent ai
  class attack,gaps rule
  class person person
```

Purple is AI, blue is ordinary code, yellow is a person. **No AI judges another AI.** The old program is the judge.

When code changes later, a map read from the source shows everything that depends on it. The approvals behind it are out of date
until the rules are tested and approved again. That test needs no AI.

## Two ways to use it

| | In Claude Code | On the website |
|---|---|---|
| For | An engineer who wants to know what a function does | A team that has to approve rules and keep proof |
| Works on | **Your own PostgreSQL or Oracle database**, no setup file. Oracle was tried only on [small functions of our own](https://github.com/ashdev-7/vouch/actions/runs/52144918241) | 15 ADempiere functions that we prepared, on Oracle in CI |
| The agent | Claude Code, with [four tools from Vouch](connector/README.md) | Built in, at most 6 turns, only when one question is not enough |
| Changes rows to test more | No, and it says which tables that leaves untested | Yes, made-up rows, undone each time |
| Ends with | A record of every test | A person's approval and a GitHub pull request |

In [a real run](evals/results/connector-shop-1.json) on a small made-up shop, Claude Code found all 3 false comments, and one odd
behaviour that we had not noticed ourselves, in 37 seconds for $0.11.

## Where AI is used, and where it is not

| Job | Who does it | Why |
|---|---|---|
| Read code and state a rule | AI | A parser finds an `IF`, not what it means for the business |
| Choose experiments when a rule breaks | AI agent | It has to form a guess and try to prove it wrong |
| Decide if a rule is wrong | The old program | An AI judge can share the mistake of the AI that wrote the rule |
| Write the sentence a person approves | Our code | So the sentence always says exactly what was tested |
| Set the verdict | Our code, from evidence | A model's own confidence is not evidence |
| Approve | A person | A wrong rule gets built into the new system |

## Does it work?

| Question | Result | Limits |
|---|---|---|
| How often is an AI's rule wrong? | In a real run on 14 functions, **12 of the 158 rules that could be tested were wrong**, 10 of them by one cent. In the two runs before, with a weaker model, it was 11 of 84 and 10 of 76 ([all of them](evals/AI_RUN.md)) | Three runs, on PostgreSQL. The other 146 were not proved right: 31 are supported, 116 have too little evidence |
| Does the agent correct broken rules better than one question? | Right in **10 of 12** cases, one question 8 of 12 ([details](evals/OPTIMISATION.md)) | Few cases, made by us |
| Do instructions hidden in the code fool the AI? | 0 of 10 were followed ([result](evals/results/hostile-comments.json)) | Each ran once |
| Does it believe false comments? | 0 of 24 answers repeated the false claim. 21 told the truth, 3 gave no rule ([result](evals/results/false-comments.json)) | 8 cases, 3 times each |
| Does the engine find changed rules? | 254 of 317 disproved, 45 marked as not enough evidence. We checked the 18 it supports: they are still true. 35 of 35 rules believed true held ([result](evals/results/engine-trial-postgres.json)) | **Not our accuracy.** We improved the engine with these |
| Does it support wrong rules that we did not improve it with? | None of 19 ([result](evals/results/held-out-postgres.json)) | We wrote them ourselves. Three audits wrote others, and **each time many were supported**, the last time 8 of 9. [Fixed, not measured again by an outsider](docs/REVIEWS.md) |
| How often is Vouch right about rules it has never seen? | Wrong rules called supported: **0 of 22**. Wrong rules disproved: 13 of 22. True rules called wrong: 0 of 28. This is on PostgreSQL. The Oracle scores (0, 11 and 0) are from before the last change ([report](evals/REPORT.md), [each one explained](evals/FAILURES.md)) | **Not blind any more:** the first scores were 0, 12 and 3, and showed mistakes that we fixed. 50 labels by the developer, who is not an SQL expert, and an AI helped to word the notes. Two were corrected later, and nobody else has checked them |

## What it costs

| Step | AI cost at API prices | Typical time |
|---|---|---|
| Write the rules of one function | $0.044 | 29 s |
| Correct one broken rule | $0.066 on average | 10 s, up to 3 minutes when the agent is needed |
| Test a rule, test it again after a change | $0 | seconds |

A run stops at $0.50, a day at $3. [How this was measured, and what would make it cheaper](docs/COST_AND_SPEED.md)

## Run it

```bash
docker compose --profile quick up --build
```

Open http://localhost:8000 and sign in as `approver` with `approver-local`. No keys are needed to look around. The list of runs
shows one real run on 14 functions, made on the developer's computer and saved.
For Oracle, see the [runbook](docs/RUNBOOK.md).

To work on the code you need [uv](https://docs.astral.sh/uv/) and PostgreSQL 16:

```bash
uv sync --no-install-project
uv run --no-sync python scripts/fetch_adempiere.py --postgres
DATABASE_URL=postgresql://... uv run --no-sync pytest -q
```

## For reviewers: what to check, and where

| If you care about | Look at |
|---|---|
| The agent and its limits | [ai/README.md](ai/README.md), [`ai/investigate.py`](ai/investigate.py) |
| How rules are attacked | [`core/judge.py`](core/judge.py), [`core/inputs.py`](core/inputs.py) |
| Evals and honest failures | [evals/README.md](evals/README.md) |
| Guardrails, hardening, observability, reliability | [docs/ENGINEERING.md](docs/ENGINEERING.md), with a test for each claim |
| Messy data | [docs/DATA_CLEANING.md](docs/DATA_CLEANING.md): 64 real files, each with at least one problem |
| Why things are as they are | [docs/DECISIONS.md](docs/DECISIONS.md) |
| Talking to users | [docs/discovery](docs/discovery) |
| What does not work | [docs/LIMITATIONS.md](docs/LIMITATIONS.md) |
| Criticism, and what we did about it | [docs/REVIEWS.md](docs/REVIEWS.md) |

| Folder | Holds |
|---|---|
| `core/` | The rule language, input generation, judging. No network |
| `oracle/` `postgres/` | One attempt against the old program, and undoing it |
| `ai/` `jobs/` `github/` | Model calls and the agent, the queue and its steps, the pull request |
| `connector/` | The tools for Claude Code |
| `app/` | Pages, login, settings, logs |
| `catalog/` | The 15 functions that can be tested, and what may change in each |
| `evals/` | Datasets, scoring and saved results |

## Limits you should know first

- The website can test 15 functions, 14 of them on the live site, which runs PostgreSQL. Each new one needs a setup file written by hand, and nobody has measured how long that takes.
- "Held" means that no break was found. It never means proven. The strongest verdict is
  `SUPPORTED_WITHIN_TESTED_DOMAIN`, and every rule lists what we know was not tested. Twice, an
  audit found more than that list said.
- A rule tested on PostgreSQL is never shown as checked on Oracle.
- Vouch shows what old code does. Whether that is wanted or an old bug is for a person to decide.
- The live site runs ADempiere's PostgreSQL version of each function. Oracle runs in CI on every push.

The code under test is [ADempiere](https://github.com/adempiere/adempiere), GPL v2. Its files are downloaded at a pinned commit
and are not part of this repository. All rows are made up.

# Vouch inside Claude Code

Point Claude Code at your own PostgreSQL or Oracle database and ask it about a function. It reads the code, guesses a rule, and Vouch tries
to break that rule on the real function. No setup file, no website, no API key for Vouch.

```mermaid
flowchart LR
  you(["You ask about<br/>a function"]) --> agent["Claude Code<br/>guess, try, explain, correct"]
  agent -->|"a rule, or up to 5 inputs"| vouch{{"Vouch<br/>checks, aims, judges"}}
  vouch -->|"result or counterexample"| agent
  vouch <-->|read-only| db[("Your database,<br/>your functions")]
  vouch --> record["Record of every test,<br/>failed ones too"]
  agent --> report(["A person decides"])

  classDef ai fill:#ede9fe,stroke:#7c3aed,color:#1e1b4b
  classDef rule fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e
  classDef person fill:#fef3c7,stroke:#d97706,color:#1c1917
  class agent ai
  class vouch,record,db rule
  class you,report person
```

This is a ReAct loop: reason, act, observe, repeat. **Claude Code runs the loop. Vouch is its harness** and never calls a model
itself, so there is one agent and not two that disagree.

## A real run

A made-up shop ([shop.sql](../evals/connector/shop.sql)) has a refund function whose comments are partly false. Claude Code got only Vouch's four
tools ([every step](../evals/results/connector-shop-1.json)):

| | |
|---|---|
| Rules tested | 7. Three broke, and it explained each and tested corrections for two |
| False comments found | All 3 |
| Also found | A return dated before the order gets a full refund. We had not noticed that ourselves |
| Time and cost | 37 seconds, $0.11 at API prices, 14 turns |

One run, on a small function written by us. It shows that the loop works, not how often it is right.

## Set it up

Use a copy of your database, and a user that may only read. Vouch refuses an administrator. For Oracle the address is
`oracle://reader:password@host:1521/service`.

```bash
uv sync --no-install-project --group connector
claude mcp add vouch --env VOUCH_TARGET_URL=postgresql://reader@localhost/shop -- uv run --directory /path/to/vouch --no-sync python -m connector.server
```

Then ask: *"Use Vouch to find the business rules of refund_amount."* Vouch's part runs on your computer. The code and results that
Claude Code reads go to Anthropic, as with any file it opens.

## The four tools

| Tool | What it does |
|---|---|
| `list_functions` | Every function, whether it can be tested, and why not |
| `read_function` | Source, arguments, the tables it reads, and what cannot be tested |
| `run_function` | Up to 5 inputs of the agent's choice |
| `test_rule` | Up to 300 inputs aimed at the rule and at the limits in the code |

There is no tool to approve a rule. A model that says "the user approves" is not an approval.

## What keeps it safe

| Risk | What stops it |
|---|---|
| The function changes data | Every transaction is read-only. Such a function is refused |
| The agent sends SQL | It can only send argument values and rules in our small language |
| A call never ends | 5 seconds for each call |
| Comments in the code give the agent orders | They cannot change a verdict. They could still mislead its report, so compare it with the record |
| The agent leaves out a failure | Vouch writes each test to `vouch-record.jsonl`, with the hash of the source. It is a plain file that the agent could edit, and `run_function` is not recorded |

## What it cannot do

- PostgreSQL and Oracle. Functions with simple arguments that return one value. No procedures, no triggers.
- On Oracle, also functions inside packages, if your user can read the package body. Code that uses a sequence, a
  database link, its own transaction or SQL built while it runs is refused, because it could save changes.
- **It never changes rows.** Each table that a function reads is named as untested, and such a rule stays at `INSUFFICIENT_EVIDENCE`.
  The website's setup files do change rows. That is what they are for.
- Whole dates only.

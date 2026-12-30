# The AI, and the harness around it

A model alone gives text. What makes it useful here is the program around it: what the model may see, what it may do, how it learns
that it is wrong, and when it must stop. This page explains that program.

There are two agent loops. On the website it is ours, described here. In Claude Code the loop is Claude's, and Vouch is
[the harness](../connector/README.md).

## The agent

```mermaid
flowchart TD
  broken["A broken rule"] --> once["One question with<br/>the failing cases"]
  once --> check{"Fits every<br/>known result?"}
  check -->|yes| attack
  check -->|no| turn
  gap["Behaviour that<br/>no rule covers"] --> turn
  turn["Agent, at most 6 turns:<br/>run, answer or give up"] -->|"run: up to 5 inputs"| guard{"Declared names,<br/>values that fit?"}
  guard -->|no| refused["Refused, with the reason"] --> turn
  guard -->|yes| old["The old program runs,<br/>then everything is undone"] --> turn
  turn -->|answer| fits{"Fits every<br/>known result?"}
  fits -->|"no: shows where"| turn
  fits -->|yes| attack["Normal attack with<br/>new inputs"]
  attack --> person(["A person decides"])

  classDef ai fill:#ede9fe,stroke:#7c3aed,color:#1e1b4b
  classDef rule fill:#e0f2fe,stroke:#0284c7,color:#0c4a6e
  class once,turn ai
  class check,guard,old,fits,attack,refused rule
```

The model decides what to try next from what it has seen. That is what makes it an agent. Everything else is ordinary code.

| Part of a harness | Here | Code |
|---|---|---|
| **Tools** | One: run the old program with chosen values. No SQL, no files, no network | `investigate.py`: `experiment` |
| **Guard on the tool** | Unknown names and values that do not fit are refused in words, so the model can correct itself | `read_value` |
| **Feedback** | A wrong answer comes back with up to 3 results that contradict it | `objection` |
| **Memory** | Every result of this function that is already known, plus its own turns | `Program.history` |
| **Stopping** | 6 turns, 5 inputs each, a token limit, three spending limits, and a pause when the AI service keeps failing | `client.py` |
| **Routing** | The cheap question first. The agent only if that fails | `correct` |
| **Checks from outside** | The agent never judges itself. The attack uses new inputs, then a person decides | `jobs/steps.py` |
| **Trace** | Every turn is saved and shown on the review page, every call with its tokens, cost and time | `agent_step`, `ai_call` |
| **Recovery** | Finished steps are saved. After a crash the work goes on from there | `jobs/worker.py` |

**Why not a bigger agent?** We measured. The agent alone was not better than one question on the first 12 cases and cost four times
as much. Using it only when needed was better on 12 new cases ([results](../evals/OPTIMISATION.md)). Fetching rules,
testing them and publishing follow the same order every time, so ordinary code does that.

**Why does it answer in JSON instead of using the tool feature of the API?** The same loop then runs with an API key and through
Claude Code, and one function checks every answer. The price is that it can take only one action in each turn.

## The five questions we ask a model

| Purpose | Model | Prompt | Sees the code? |
|---|---|---|---|
| Write rules | Sonnet 5.6 | `extract-v3` | Yes |
| Turn another tool's rule into a check | Sonnet 5.6 | `translate-v3` | **No**, so it cannot quietly correct a wrong rule |
| Correct a rule | Sonnet 5.6 | `repair-v3` | Yes |
| Investigate | Sonnet 5.6 | `investigate-v2` | Yes, and can run it |
| Judge by reading (evals only) | Sonnet 5.6 | `judge-v2` | Yes |

A changed prompt gets a new version name, which is logged with every call.

## What every answer must pass

1. The JSON schema, enforced by the API and checked again by us. One second chance, with less thinking.
2. Our own parser for the rule language. Nothing a model writes is ever run as code.
3. The quoted line must exist in the source.
4. A correction must not just leave out the failing example (`only_dodges`).

## Known weak points

- The agent's prompt has not been tested against hostile comments yet. The rule-writing prompt has.
- Explaining uncovered behaviour has only been tested with scripted answers.
- Rules that need more than 8 levels of nesting cannot be written, and the agent gives up on them.

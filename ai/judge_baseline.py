"""Version V0 in the evals: the AI reads the code and judges a rule without running anything (PRD 22.3)."""

from ai.client import AiClient
from ai.extract import unit_text
from ai.schemas import JudgeOut
from core.harness import Harness

MODEL, PROMPT = "claude-sonnet-5-6", "judge-v2"  # the stronger model, so that the comparison is fair


def judge(ai: AiClient, harness: Harness, source: str, rule: dict) -> JudgeOut:
    text = "\n".join(
        [
            unit_text(harness, source),
            "<rule>",
            f"when: {rule['when']}",
            f"target: {rule['target']}",
            f"expect: {rule['expect']}",
            "</rule>",
        ]
    )
    return ai.ask("judge", MODEL, PROMPT, text, JudgeOut)

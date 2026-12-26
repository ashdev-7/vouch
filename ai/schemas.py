"""What the AI must return. The API enforces the shape, and we check everything again (PRD 10.2)."""

from typing import Literal

from pydantic import BaseModel

Kind = Literal["calculation", "condition", "status_change", "lookup"]


class Cite(BaseModel):
    start: int
    end: int
    quote: str


class RuleOut(BaseModel):
    title: str
    kind: Kind
    when: str
    target: str
    expect: str
    cites: list[Cite]


class NotExpressible(BaseModel):
    description: str
    reason: str
    cites: list[Cite]


class ExtractOut(BaseModel):
    rules: list[RuleOut]
    not_expressible: list[NotExpressible]


class RepairOut(BaseModel):
    drop: bool
    reason: str
    rule: RuleOut | None


class Change(BaseModel):
    name: str
    value: str | None


class StepOut(BaseModel):
    """One turn of the investigating agent."""

    why: str
    action: Literal["run", "answer", "give_up"]
    inputs: list[list[Change]]
    rule: RuleOut | None


class JudgeOut(BaseModel):
    verdict: Literal["true", "false"]
    reason: str


class CheckOut(BaseModel):
    title: str
    kind: Kind
    when: str
    target: str
    expect: str


class Untranslated(BaseModel):
    description: str
    reason: str


class ClaimOut(BaseModel):
    number: int
    checks: list[CheckOut]
    untranslated: list[Untranslated]


class TranslateOut(BaseModel):
    rules: list[ClaimOut]

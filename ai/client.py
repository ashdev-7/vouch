"""Every model call goes through ask(): budget, call, log row, checks (PRD 10.2 and 19)."""

import threading
import time
from decimal import Decimal
from pathlib import Path

import anthropic
from pydantic import BaseModel, ValidationError

from ai.claude_code import ClaudeCode, as_text
from app.config import PRICES, Settings
from app.db import Database, audit

# The longest real answers so far, thinking included: extract 28,094, translate 6,776, investigate 6,335, repair 1,917.
MAX_TOKENS = {"extract": 40_000, "investigate": 12_000, "repair": 8_000}
OTHER_TOKENS = 16_000
TIMEOUT_SECONDS = 180
PROMPTS = Path(__file__).parent / "prompts"
FAILURES_IN_A_ROW, PAUSE_MINUTES = 5, 5
MILLION = Decimal(1_000_000)


class AiError(Exception):
    """The message is shown to the user. `kind` is a status of the ai_call table, or paused."""

    MESSAGES = {
        "over_budget": "AI budget used up",
        "paused": "The AI service keeps failing, so calls are paused for a few minutes",
        "invalid_output": "The AI answer could not be used",
        "refused": "The AI declined to answer",
        "error": "The AI service did not respond. Try this unit again",
        "timeout": "The AI service did not respond. Try this unit again",
    }

    def __init__(self, kind: str, detail: str = ""):
        super().__init__(self.MESSAGES[kind])
        self.kind, self.detail = kind, detail


class AiClient:
    def __init__(self, db: Database, settings: Settings, api=None):
        self.db, self.settings = db, settings
        self.lock = threading.Condition()
        self.promised = Decimal(0)  # what the calls that are under way can still cost
        # The SDK waits longer after each failure, adds randomness and respects Retry-After.
        local = ClaudeCode() if settings.ai == "claude-code" else None
        self.api = (
            api
            or local
            or anthropic.Anthropic(api_key=settings.llm_key or "missing", max_retries=2, timeout=TIMEOUT_SECONDS)
        )

    def ask(
        self,
        purpose: str,
        model: str,
        prompt: str,
        user: str,
        schema: type[BaseModel],
        run_id=None,
        rule_id=None,
        stable: str = "",
    ) -> BaseModel:
        """A checked answer. If the shape is wrong, it is asked once more with the error, and to think less.

        stable: the start of the message if several calls share it. It is cached, so repeating it is cheap."""
        effort = "medium"
        for final in (False, True):
            messages = [{"role": "user", "content": content(stable, user)}]
            try:
                return self._once(purpose, model, prompt, messages, schema, run_id, rule_id, effort)
            except AiError as error:
                if final or error.kind != "invalid_output":
                    raise
                note = f"Your last answer could not be used: {error.detail}\nAnswer again in the required form."
                user, effort = f"{user}\n\n{note}", "low"
        raise AssertionError("unreachable")

    def _once(self, purpose, model, prompt, messages, schema, run_id, rule_id, effort) -> BaseModel:
        system = (PROMPTS / f"{prompt}.txt").read_text(encoding="utf-8")
        row = {"run_id": run_id, "rule_id": rule_id, "purpose": purpose, "model": model, "prompt": prompt}
        longest = MAX_TOKENS.get(purpose, OTHER_TOKENS)
        estimate = worst_cost(model, len(system) + len(as_text(messages[0]["content"])), longest)
        with self.lock:  # two units ask at the same time, and both must fit in the budget
            while not (limit := self.over_budget(estimate, run_id)):
                if not self.over_budget(estimate + self.promised, run_id):
                    self.promised += estimate
                    break
                self.lock.wait()  # it fits if the calls under way cost less than they could, so see what they cost
        if limit:
            self._log(row, "over_budget", 0, error=f"{limit} limit")
            audit(self.db, "vouch", "budget stop", run_id, limit=limit, purpose=purpose)
            raise AiError("over_budget", limit)
        try:
            return self._send(row, system, messages, schema, effort, longest)
        finally:
            with self.lock:
                self.promised -= estimate
                self.lock.notify_all()

    def _send(self, row: dict, system: str, messages: list, schema, effort: str, longest: int) -> BaseModel:
        if self.paused():
            raise AiError("paused")
        start = time.perf_counter()
        try:
            reply = self.api.messages.create(
                model=row["model"],
                max_tokens=longest,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=messages,
                output_config={
                    "effort": effort,
                    "format": {"type": "json_schema", "schema": anthropic.transform_schema(schema)},
                },
            )
        except anthropic.APITimeoutError as error:
            self._log(row, "timeout", start, error=type(error).__name__)
            raise AiError("timeout") from error
        except anthropic.APIError as error:
            detail = f"{type(error).__name__} {getattr(error, 'status_code', '')}"
            detail += f" {error}" if self.settings.ai == "claude-code" else ""  # for example a usage limit
            self._log(row, "error", start, error=detail)
            raise AiError("error", detail) from error
        status, answer, detail = read(reply, schema)
        self._log(row, status, start, reply.usage, detail)
        if status != "ok":
            raise AiError(status, detail)
        return answer

    def paused(self) -> bool:
        """After 5 failed calls in a row nothing is sent for 5 minutes. The calls are in the database, so every
        copy of the app agrees. The first call after the pause decides if it goes on."""
        row = self.db.one(
            "SELECT count(*) FILTER (WHERE status IN ('error', 'timeout')) AS failed, "
            "max(created_at) > now() - make_interval(mins => %s) AS recent "
            "FROM (SELECT status, created_at FROM ai_call WHERE status <> 'over_budget' "
            "ORDER BY id DESC LIMIT %s) last",
            [PAUSE_MINUTES, FAILURES_IN_A_ROW],
        )
        return row["failed"] == FAILURES_IN_A_ROW and row["recent"]

    def over_budget(self, estimate: Decimal, run_id) -> str | None:
        """The name of the limit that this call could pass, or None."""
        spent = self.db.one(
            "SELECT coalesce(sum(cost_usd), 0) AS project, "
            "coalesce(sum(cost_usd) FILTER (WHERE created_at > now() - interval '1 day'), 0) AS day, "
            "coalesce(sum(cost_usd) FILTER (WHERE run_id = %s), 0) AS run FROM ai_call",
            [run_id],
        )
        limits = {
            "project": self.settings.budget_project,
            "day": self.settings.budget_day,
            "run": self.settings.budget_run,
        }
        return next((name for name, limit in limits.items() if spent[name] + estimate > limit), None)

    def _log(self, row: dict, status: str, start: float, usage=None, error: str = "") -> None:
        tokens = counts(usage)
        self.db.run(
            "INSERT INTO ai_call (run_id, rule_id, purpose, model, prompt_version, input_tokens, "
            "cached_tokens, output_tokens, cost_usd, latency_ms, status, error) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)",
            [
                *row.values(),
                tokens["input"] + tokens["written"],
                tokens["cached"],
                tokens["output"],
                cost(row["model"], tokens),
                round((time.perf_counter() - start) * 1000) if start else 0,
                status,
                error[:300] or None,
            ],
        )


def read(reply, schema: type[BaseModel]) -> tuple[str, BaseModel | None, str]:
    """(status, answer, detail). Usage is logged even when the answer is unusable, because it was paid for."""
    if reply.stop_reason == "refusal":
        return "refused", None, "refusal"
    if reply.stop_reason != "end_turn":
        return "invalid_output", None, f"stopped early: {reply.stop_reason}"
    text = "".join(block.text for block in reply.content if block.type == "text")
    try:
        return "ok", schema.model_validate_json(text), ""
    except ValidationError as error:
        first = error.errors()[0]
        return "invalid_output", None, f"{'.'.join(map(str, first['loc']))}: {first['msg']}"


def counts(usage) -> dict[str, int]:
    if usage is None:
        return {"input": 0, "output": 0, "cached": 0, "written": 0}
    return {
        "input": usage.input_tokens,
        "output": usage.output_tokens,
        "cached": usage.cache_read_input_tokens or 0,
        "written": usage.cache_creation_input_tokens or 0,
    }


def cost(model: str, tokens: dict[str, int]) -> Decimal:
    given, made, cached, written = PRICES[model]
    total = tokens["input"] * given + tokens["output"] * made
    return (total + tokens["cached"] * cached + tokens["written"] * written) / MILLION


def content(stable: str, user: str) -> str | list[dict]:
    if not stable:
        return user
    first = {"type": "text", "text": stable, "cache_control": {"type": "ephemeral"}}
    return [first, {"type": "text", "text": user}]


def worst_cost(model: str, characters: int, longest: int) -> Decimal:
    """The most one call can cost: about 2.5 characters a token, nothing cached, the longest answer."""
    return cost(model, {"input": 0, "written": characters * 2 // 5, "cached": 0, "output": longest})

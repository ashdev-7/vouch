"""The four steps of a unit: extract, attack, repair, gaps. Each can be repeated safely (PRD 14)."""

import json
import uuid
from collections.abc import Callable
from contextlib import contextmanager

from psycopg.types.json import Jsonb

from ai.client import AiClient, AiError
from ai.extract import extract, problem_with, usable
from ai.repair import MAX_REPAIRS, only_dodges, repair
from ai.schemas import RuleOut
from ai.translate import as_rules, translate
from app.db import Database
from core.claims import doubts
from core.gaps import find_gaps
from core.harness import Harness
from core.inputs import generate
from core.judge import NO_NUMBER, attack, parse_rule
from core.render import sentence
from core.values import show
from jobs.evidence import failing_cases, input_of, outcome_of, save_verdict
from jobs.queue import hold

NO_SENTENCE = "This rule cannot be tested, so there is no checked sentence for it."
EXPLORE = 100  # inputs tried in the gaps step, on top of those that tested rules


class UnitSteps:
    def __init__(self, db: Database, ai: AiClient, job: dict, unit: dict, harness: Harness, open_evidence: Callable):
        self.db, self.ai, self.job, self.unit, self.harness = db, ai, job, unit, harness
        self.open_evidence = open_evidence  # opened late: the AI step does not need the test database
        self.source = unit["source_text"]
        self.seed = job["run_seed"]

    @contextmanager
    def saving(self):
        """A transaction that is refused if another worker has taken over the job."""
        with self.db.tx() as tx:
            hold(tx, self.job)
            yield tx

    def rules(self, where: str) -> list[dict]:
        sql = f"SELECT * FROM rule WHERE run_id = %s AND unit_id = %s AND {where} ORDER BY created_at, title"  # noqa: S608
        return self.db.all(sql, [self.job["run_id"], self.unit["id"]])

    def extract(self) -> None:
        if self.rules("true"):
            return  # saved before a restart
        if claims := self.claims():
            return self.translate(claims)
        answer = extract(self.ai, self.harness, self.source, self.job["run_id"])
        with self.saving() as tx:
            for rule, problem in usable(answer, self.harness, self.source):
                self.save_rule(tx, rule, "ai", problem)
            for item in answer.not_expressible:
                self.save_unexpressed(tx, item)
        return None

    def claims(self) -> list[dict]:
        sql = "SELECT * FROM claim WHERE run_id = %s AND unit_id = %s ORDER BY position"
        return self.db.all(sql, [self.job["run_id"], self.unit["id"]])

    def translate(self, claims: list[dict]) -> None:
        """Turn another tool's rules into checks. Every claim leaves at least one row, tested or not."""
        answer = translate(self.ai, self.harness, claims, self.job["run_id"])
        with self.saving() as tx:
            for claim, checks in zip(claims, answer, strict=True):
                for rule, problem in as_rules(checks, claim, self.harness, self.source):
                    self.save_rule(tx, rule, "imported", problem, claim_id=claim["id"])

    def save_rule(self, tx, rule: RuleOut, origin: str, problem: str | None, parent=None, claim_id=None) -> None:
        shown = NO_SENTENCE
        if problem is None:
            shown = sentence(parse_rule(rule.model_dump(), self.harness), self.harness)
        tx.execute(
            "INSERT INTO rule (id, run_id, unit_id, parent_id, version, title, kind, when_expr, target, "
            "expect_expr, sentence, cites, origin, status, confidence, confidence_why, claim_id) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (parent_id) DO NOTHING",
            [
                uuid.uuid4(), self.job["run_id"], self.unit["id"], parent and parent["id"],
                parent["version"] + 1 if parent else 1, rule.title[:200], rule.kind, rule.when, rule.target,
                rule.expect, shown, Jsonb([c.model_dump() for c in rule.cites]), origin,
                "cannot_test" if problem else "testable", "low" if problem else None,
                Jsonb([problem]) if problem else None, parent["claim_id"] if parent else claim_id,
            ],
        )  # fmt: skip

    def save_unexpressed(self, tx, item) -> None:
        """Behaviour the AI saw but could not write as a check. The reviewer should know about it."""
        rule = RuleOut(title=item.description, kind="condition", when="", target="", expect="", cites=item.cites)
        self.save_rule(tx, rule, "ai", f"The rule language cannot express this: {item.reason}")

    def attack(self) -> None:
        rules = self.rules("status = 'testable'")
        evidence = self.open_evidence() if rules else None
        claims = [rule["claim_id"] for rule in rules if rule["claim_id"]]  # in a retest they belong to an older run
        rows = self.db.all("SELECT id, wording FROM claim WHERE id = ANY(%s)", [claims])
        wording = {row["id"]: row["wording"] for row in rows}
        for rule in rules:
            as_check = {"when": rule["when_expr"], "target": rule["target"], "expect": rule["expect_expr"]}
            parsed = parse_rule(as_check, self.harness)
            verdict = attack(parsed, self.harness, self.source, evidence.today, evidence.run, self.seed)
            translation = None
            if rule["origin"] == "imported":
                translation = doubts(wording[rule["claim_id"]], rule["when_expr"], rule["expect_expr"])
            save_verdict(self.db, self.job, self.harness, rule, verdict, translation, evidence.sandbox.differs)

    def repair(self) -> None:
        """Up to two corrections for each broken rule. Every version stays in the record."""
        for _ in range(MAX_REPAIRS):
            waiting = "status = 'broken' AND NOT EXISTS (SELECT 1 FROM rule child WHERE child.parent_id = rule.id)"
            broken = self.rules(f"{waiting} AND version <= {MAX_REPAIRS} AND confidence_why = '[]'::jsonb")
            for rule in broken:
                self._repair_one(rule)
            self.attack()

    def _repair_one(self, rule: dict) -> None:
        cases = [
            {
                "input": c["input"],
                "expected": show(c["expected"]),
                "actual": actual(c["outcome"], rule["target"]),
            }
            for c in failing_cases(self.db, rule)
        ]
        try:
            answer = repair(self.ai, self.harness, self.source, rule, cases, self.job["run_id"])
        except AiError as error:
            return self.note(rule, f"Not repaired: {error}")
        if answer.drop or answer.rule is None:
            return self.note(rule, f"The AI could not correct this rule: {answer.reason}")
        problem = problem_with(answer.rule, self.harness, self.source)
        if problem is None and only_dodges(answer.rule, cases, self.harness, self.source):
            problem = "The correction only avoids the failing example, so it was refused"
        with self.saving() as tx:
            self.save_rule(tx, answer.rule, "ai_repair", problem, parent=rule)
        return None

    def note(self, rule: dict, text: str) -> None:
        with self.saving() as tx:
            tx.execute("UPDATE rule SET confidence_why = %s WHERE id = %s", [json.dumps([text]), rule["id"]])

    def gaps(self) -> None:
        """Look for behaviour that no surviving rule covers, also with inputs no rule asked for."""
        evidence = self.open_evidence()
        inputs = generate(self.harness, [], self.source, evidence.today, self.seed, EXPLORE)
        explored = [evidence.run(env).attempt_id for env in inputs]
        rows = self.db.all(
            "SELECT * FROM attempt WHERE id = ANY(%s) OR id IN (SELECT ra.attempt_id FROM rule_attempt ra "
            "JOIN rule r ON r.id = ra.rule_id WHERE r.run_id = %s AND r.unit_id = %s) ORDER BY id",
            [[i for i in explored if i], self.job["run_id"], self.unit["id"]],
        )
        attempts = []
        for row in rows:
            env, day = input_of(row)
            if day == evidence.today:
                attempts.append((env, outcome_of(row), tuple(row["blocks"] or ())))
        whens = []
        for rule in self.rules("status IN ('held', 'weak')"):
            as_check = {"when": rule["when_expr"], "target": rule["target"], "expect": rule["expect_expr"]}
            whens.append(parse_rule(as_check, self.harness).when)
        found = find_gaps(attempts, whens, evidence.today, self.harness)
        with self.saving() as tx:
            owner = [self.job["run_id"], self.unit["id"]]
            tx.execute("DELETE FROM gap WHERE run_id = %s AND unit_id = %s AND resolution IS NULL", owner)
            for gap in found:
                tx.execute(
                    "INSERT INTO gap (run_id, unit_id, attempt_id, description, cases) VALUES (%s, %s, %s, %s, %s)",
                    [*owner, gap.attempt_id, gap.description, gap.cases],
                )


def actual(outcome, target: str) -> str:
    """What the old program did, in words."""
    if outcome.kind == "app_error":
        return "an error" if outcome.error == NO_NUMBER else f"error {outcome.error}"
    if target == "error":
        return "no error"
    return show(outcome.values.get(target))

"""The four steps of a unit: extract, attack, repair, gaps. Each can be repeated safely (PRD 14)."""

import json
import logging
import uuid
from collections.abc import Callable, Iterable, Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from contextvars import copy_context
from functools import partial

from psycopg.types.json import Jsonb

from ai.client import AiClient
from ai.extract import extract, same_check, usable
from ai.investigate import Found, Program, correct, investigate, unexplained
from ai.repair import MAX_REPAIRS
from ai.schemas import RuleOut
from ai.translate import as_rules, translate
from app.db import Database
from core.blind import reached_source
from core.claims import doubts
from core.gaps import find_gaps
from core.harness import Harness
from core.inputs import generate
from core.judge import NO_NUMBER, attack, parse_rule
from core.render import sentence
from core.values import show
from jobs.evidence import failing_cases, input_of, outcome_of, save_verdict
from jobs.queue import hold

log = logging.getLogger("vouch.steps")
NO_SENTENCE = "This rule cannot be tested, so there is no checked sentence for it."
AT_ONCE = 3  # rules of one unit that the AI works on at the same time
MAX_EXPLAINED = 2  # unexplained behaviours the AI looks into, for each unit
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

    def save_rule(self, tx, rule: RuleOut, origin: str, problem: str | None, parent=None, claim_id=None) -> uuid.UUID:
        shown, new = NO_SENTENCE, uuid.uuid4()
        if problem is None:
            try:
                shown = sentence(parse_rule(rule.model_dump(), self.harness), self.harness)
            except Exception as error:  # one rule must not cost all others, which are saved together with it
                log.exception("no sentence for a rule")
                problem = f"Vouch has no sentence for this rule ({type(error).__name__}), so nobody could approve it"
        tx.execute(
            "INSERT INTO rule (id, run_id, unit_id, parent_id, version, title, kind, when_expr, target, "
            "expect_expr, sentence, cites, origin, status, verdict, verdict_why, claim_id) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) "
            "ON CONFLICT (parent_id) DO NOTHING",
            [
                new, self.job["run_id"], self.unit["id"], parent and parent["id"],
                parent["version"] + 1 if parent else 1, rule.title[:200], rule.kind, rule.when, rule.target,
                rule.expect, shown, Jsonb([c.model_dump() for c in rule.cites]), origin,
                "cannot_test" if problem else "testable", "INSUFFICIENT_EVIDENCE" if problem else None,
                Jsonb([problem]) if problem else None, parent["claim_id"] if parent else claim_id,
            ],
        )  # fmt: skip
        return new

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
            verdict = attack(
                parsed, self.harness, reached_source(self.harness.unit), evidence.today, evidence.run, self.seed
            )
            translation = None
            if rule["origin"] == "imported":
                others = [
                    (r["when_expr"], r["expect_expr"])
                    for r in self.rules("origin = 'imported' AND expect_expr <> ''")
                    if r["claim_id"] == rule["claim_id"] and r["id"] != rule["id"]
                ]
                translation = doubts(wording[rule["claim_id"]], rule["when_expr"], rule["expect_expr"], others)
            save_verdict(self.db, self.job, self.harness, rule, parsed, evidence, verdict, translation)

    def repair(self) -> None:
        """Up to two corrections for each broken rule. Every version stays in the record."""
        for _ in range(MAX_REPAIRS):
            tried = "SELECT 1 FROM agent_step s WHERE s.rule_id = rule.id AND s.about = 'repair'"
            broken = self.rules(f"status = 'broken' AND version <= {MAX_REPAIRS} AND NOT EXISTS ({tried})")
            work = [partial(self._correct, rule, self._program()) for rule in broken]
            for rule, found in zip(broken, side_by_side(work), strict=True):
                self._save_correction(rule, found)
            self.attack()

    def _correct(self, rule: dict, program: Program) -> Found:
        cases = [
            {
                "input": c["input"],
                "expected": show(c["expected"]),
                "actual": actual(c["outcome"], rule["target"]),
            }
            for c in failing_cases(self.db, rule)
        ]
        return correct(self.ai, program, rule, cases, self.job["run_id"])

    def _save_correction(self, rule: dict, found: Found) -> None:
        with self.saving() as tx:
            self._save_steps(tx, rule["id"], "repair", found)
            if found.rule:
                self.save_rule(tx, found.rule, "ai_repair", None, parent=rule)
            else:
                why = [f"Not corrected by the AI: {found.reason}"]
                tx.execute("UPDATE rule SET verdict_why = %s WHERE id = %s", [json.dumps(why), rule["id"]])

    def _program(self) -> Program:
        evidence = self.open_evidence()
        evidence.check_stop()
        return Program(self.harness, self.source, evidence.today, evidence.run, evidence.past())

    def _save_steps(self, tx, rule_id, about: str, found: Found) -> None:
        for step in found.steps:
            tx.execute(
                "INSERT INTO agent_step (rule_id, about, turn, action, why, seen) VALUES (%s, %s, %s, %s, %s, %s)",
                [rule_id, about, step["turn"], step["action"], clean(step["why"]), clean(step["seen"])],
            )

    def gaps(self) -> None:
        """Look for behaviour that no rule covers, ask the AI to explain it, and keep what is still unexplained."""
        found = self._find_gaps()
        imported = bool(self.claims())  # the AI adds nothing of its own to the rules of another tool
        if found and not imported and self._explain(found[:MAX_EXPLAINED]):
            self.attack()
            self.repair()
            found = self._find_gaps()
        with self.saving() as tx:
            owner = [self.job["run_id"], self.unit["id"]]
            tx.execute("DELETE FROM gap WHERE run_id = %s AND unit_id = %s AND resolution IS NULL", owner)
            for gap in found:
                tx.execute(
                    "INSERT INTO gap (run_id, unit_id, attempt_id, description, cases) VALUES (%s, %s, %s, %s, %s)",
                    [*owner, gap.attempt_id, gap.description, gap.cases],
                )

    def _explain(self, gaps: list) -> bool:
        """True if there are new rules, also those saved before a restart."""
        if not self.db.one("SELECT explained FROM job WHERE id = %s", [self.job["id"]])["explained"]:
            run_id = self.job["run_id"]
            tasks = [unexplained(gap.description) for gap in gaps]
            work = [partial(investigate, self.ai, self._program(), task, [], run_id) for task in tasks]
            answers = list(side_by_side(work))
            known = {same_check(as_rule(r), self.harness) for r in self.rules("true")}
            with self.saving() as tx:
                for found in answers:
                    if found.rule and (check := same_check(found.rule, self.harness)) not in known:
                        known.add(check)
                        self._save_steps(tx, self.save_rule(tx, found.rule, "ai_gap", None), "gap", found)
                tx.execute("UPDATE job SET explained = true WHERE id = %s", [self.job["id"]])
        return bool(self.rules("origin = 'ai_gap'"))

    def _find_gaps(self) -> list:
        evidence = self.open_evidence()
        inputs = generate(self.harness, [], reached_source(self.harness.unit), evidence.today, self.seed, EXPLORE)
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
        rules = [
            parse_rule(as_rule(rule).model_dump(), self.harness) for rule in self.rules("status IN ('held', 'weak')")
        ]
        return find_gaps(attempts, rules, evidence.today, self.harness)


def side_by_side(work: Iterable[Callable[[], Found]]) -> Iterator[Found]:
    """The answers in order. Waiting for the AI takes most of the time, so several rules wait together. Runs of the
    old program still happen one at a time (jobs/evidence.py)."""
    with ThreadPoolExecutor(AT_ONCE) as pool:
        yield from [f.result() for f in [pool.submit(copy_context().run, one) for one in work]]


def as_rule(row: dict) -> RuleOut:
    """A row of the rule table in the shape the AI gives."""
    return RuleOut(
        title=row["title"], kind=row["kind"], when=row["when_expr"], target=row["target"],
        expect=row["expect_expr"], cites=row["cites"],
    )  # fmt: skip


def clean(text: str) -> str:
    """PostgreSQL cannot store a zero byte."""
    return text.replace("\0", "")


def actual(outcome, target: str) -> str:
    """What the old program did, in words."""
    if outcome.kind == "app_error":
        return "an error" if outcome.error == NO_NUMBER else f"error {outcome.error}"
    if target == "error":
        return "no error"
    return show(outcome.values.get(target))

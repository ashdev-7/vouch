"""Test rules outside the web app, on Oracle or on the PostgreSQL trial database."""

import json
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import UTC, date, datetime
from itertools import repeat

from core.blind import gaps_of, reached_source
from core.confidence import verdict_of
from core.evidence_key import engine_version
from core.harness import Harness, base_case, harnesses
from core.inputs import LIMIT
from core.judge import DayChanged, Outcome, Verdict, attack, differences, parse_rule
from core.language import CannotTest
from core.render import sentence
from core.sources import ROOT
from oracle.pool import OraclePool
from oracle.preflight import preflight, valid_in
from oracle.sandbox import Sandbox
from postgres.access import PostgresAccess
from postgres.sandbox import only_the_port

OPEN_AT_ONCE = 2
PROCESSES = 3
FIXED = "add_months(add_days(first_of_month(doc_date), fix_day - 1), month_offset"


def two_moves(condition: str) -> str:
    """The code moves by the offset first and by one more month after that. At month ends the order matters."""
    return f"if({condition}, add_months({FIXED}), 1), {FIXED}))"


class Tester:
    def __init__(self, open_sandbox, is_valid, name: str):
        self.open, self.is_valid, self.name = open_sandbox, is_valid, name
        self.url = ""  # PostgreSQL only: the test database that is built already, for another process
        self.sandboxes: dict[str, tuple] = {}
        self.cache: dict[tuple, Outcome] = {}
        self.runs = 0
        self.limit = LIMIT

    def sandbox(self, unit: str) -> tuple[Sandbox, date]:
        """Each open sandbox holds a connection and the pool has 4, so the one used longest ago is closed."""
        found = self.sandboxes.pop(unit, None)
        if found is None:
            if len(self.sandboxes) == OPEN_AT_ONCE:
                self.sandboxes.pop(next(iter(self.sandboxes)))[0].close()
            opened = self.open(harnesses()[unit])
            found = opened, opened.today()
        self.sandboxes[unit] = found  # last in the dict means used last
        return found

    def preflight(self, harness: Harness) -> str | None:
        if harness.call.procedure and self.name == "postgres":
            return "skipped: ADempiere has no PostgreSQL version"
        return preflight(harness, self.open, self.is_valid)

    def test(self, rule: dict, targeted: bool = True, seed: int = 1) -> Verdict:
        """If midnight passes, the rule starts again with the new date, as in the app."""
        try:
            return self._test(rule, targeted, seed)
        except DayChanged:
            self.sandboxes.pop(rule["unit"])[0].close()
            self.cache.clear()  # those results belong to yesterday
            return self._test(rule, targeted, seed)

    def _test(self, rule: dict, targeted: bool, seed: int) -> Verdict:
        unit = rule["unit"]
        harness = harnesses()[unit]
        sandbox, today = self.sandbox(unit)

        def run(env: dict, fresh: bool) -> Outcome:
            key = (unit, *env.values())
            if fresh or key not in self.cache:
                self.runs += 1
                outcome = sandbox.run(env, today)
                self.cache.setdefault(key, outcome)
                return outcome
            return self.cache[key]

        try:
            parsed = parse_rule(rule, harness)
        except CannotTest as error:
            return Verdict("cannot_test", reason=str(error))
        return attack(parsed, harness, reached_source(unit), today, run, seed, self.limit, targeted)

    def report(self, rule: dict, targeted: bool = True, seed: int = 1) -> dict:
        """The rule and its verdict as plain values, for a results file."""
        runs = self.runs
        verdict = self.test(rule, targeted, seed)
        found = {"status": verdict.status, "reason": verdict.reason, "tries": verdict.tries}
        found |= {"applicable": verdict.applicable, "database_runs": self.runs - runs}
        if verdict.status != "cannot_test":
            harness = harnesses()[rule["unit"]]
            sandbox, today = self.sandbox(rule["unit"])  # what is known to differ on PostgreSQL counts, as in the app
            found["not_tested"] = [*sandbox.differs, *gaps_of(parse_rule(rule, harness), harness, verdict, today)]
            found["verdict"] = verdict_of(verdict, 0, self.name, not_tested=found["not_tested"])[0]
            found["domain"] = verdict.domain
            if self.name == "postgres" and only_the_port(rule["unit"], verdict):
                found["only_the_port"] = True  # it may still be right about the Oracle code
            found["sentence"] = sentence(parse_rule(rule, harness), harness)
        for check in verdict.checks:
            if check.minimal:
                base = base_case(harness, self.sandbox(rule["unit"])[1])
                found["changed"] = differences(check.env, base)
                found["expected"] = check.expected
                found["actual"] = check.outcome.values.get(rule["target"], check.outcome.detail)
        return rule | found


def connect(kind: str, built: str = "") -> Tester:
    """built: `url` of another Tester. Without it the PostgreSQL test database is wiped and built again."""
    sys.stdout.reconfigure(encoding="utf-8")  # the Windows console cannot print × otherwise
    if kind == "oracle":
        pool = OraclePool("VOUCH_RUN", os.environ["ORACLE_PASSWORD"], os.environ["ORACLE_DSN"])
        return Tester(lambda harness: Sandbox(pool, harness), valid_in(pool), kind)
    url = os.environ["TRIAL_POSTGRES_URL"]
    access = PostgresAccess(url)
    access.url = built
    if not access.is_awake():
        sys.exit("The trial database does not answer")
    tester = Tester(access.open, access.is_valid, kind)
    tester.url = access.url
    return tester


def reports(kind: str, rules: list[dict]) -> list[dict]:
    """The report of each rule, in the same order. The rules of one function stay in one process."""
    built, units = connect(kind).url, list(dict.fromkeys(rule["unit"] for rule in rules))
    groups = [[(n, rule) for n, rule in enumerate(rules) if rule["unit"] == unit] for unit in units]
    with ProcessPoolExecutor(PROCESSES) as pool:
        done = pool.map(some_reports, repeat(kind), repeat(built), groups)
        return [report for _, report in sorted((found for part in done for found in part), key=lambda f: f[0])]


def some_reports(kind: str, built: str, rules: list[tuple[int, dict]]) -> list[tuple[int, dict]]:
    tester = connect(kind, built)
    return [(n, tester.report(rule)) for n, rule in rules]


def made() -> dict:
    """Which engine gave a result, and where. A number without this cannot be checked later."""
    env = os.environ
    run = (
        f"https://github.com/{env['GITHUB_REPOSITORY']}/actions/runs/{env['GITHUB_RUN_ID']}"
        if "GITHUB_RUN_ID" in env
        else None
    )
    at = datetime.now(UTC).isoformat(timespec="seconds")
    return {"at": at, "engine": engine_version(), "commit": env.get("GITHUB_SHA"), "run": run}


def save(name: str, data) -> None:
    if isinstance(data, dict):
        data = {"made": made()} | data
    target = ROOT / "evals" / "results" / f"{name}.json"
    text = json.dumps(data, indent=1, default=str, ensure_ascii=False)
    target.write_text(text + "\n", encoding="utf-8", newline="\n")

"""Test the rules of a finished run again with today's engine, without any AI call.

For a run that nobody has decided on yet: a decision belongs to the evidence it was made on. The rules, the AI's
corrections and its notes stay as they are. Only the results of the tests are replaced.

Usage: python scripts/retest_run.py <run id> [function ...]    without names, all of its functions
"""

import json
import sys
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from itertools import repeat
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import load
from app.db import Database
from core.harness import harnesses
from jobs.evidence import Evidence
from jobs.steps import UnitSteps
from postgres.access import PostgresAccess
from postgres.sandbox import PostgresSandbox

AT_ONCE = 3  # functions
NOTE = "Not corrected by the AI"
WHICH = (
    "run_id = %s AND unit_id = %s AND (status IN ('held', 'weak', 'broken', 'unstable', 'testable') "
    "OR (status = 'cannot_test' AND verdict = 'BLOCKED_BY_ENVIRONMENT'))"
)


def one_function(job: dict, seed: int, url: str, trial_url: str) -> str:
    db = Database(url)
    db.open()
    unit = db.one("SELECT * FROM code_unit WHERE id = %s", [job["unit_id"]])
    harness, owner = harnesses()[unit["name"]], [job["run_id"], job["unit_id"]]
    sandbox = PostgresSandbox(trial_url, harness)
    evidence = Evidence(db, sandbox, unit, harness, sandbox.today(), lambda: None)
    steps = UnitSteps(db, None, job | {"run_seed": seed}, unit, harness, lambda: evidence)
    notes = {r["id"]: r["verdict_why"] for r in steps.rules("status = 'broken'") if NOTE in str(r["verdict_why"])}
    with db.tx() as tx:
        tx.execute("UPDATE job SET status = 'running', heartbeat_at = now() WHERE id = %s", [job["id"]])
        again = f"SELECT id FROM rule WHERE {WHICH}"  # noqa: S608
        tx.execute(f"DELETE FROM rule_attempt WHERE rule_id IN ({again})", owner)  # noqa: S608
        tx.execute(f"UPDATE rule SET status = 'testable' WHERE {WHICH}", owner)  # noqa: S608
    steps.attack()
    for rule_id, why in notes.items():
        db.run("UPDATE rule SET verdict_why = %s WHERE id = %s AND status = 'broken'", [json.dumps(why), rule_id])
    db.run("UPDATE job SET status = 'done' WHERE id = %s", [job["id"]])
    found = dict(Counter(rule["verdict"] for rule in steps.rules("true")))
    sandbox.close()
    db.close()
    return f"{unit['name']}: {found}"


def main(run_id: str, only: list[str]) -> None:
    settings = load()
    db, trial = Database(settings.database_url), PostgresAccess(settings.sandbox_url)
    db.open()
    if db.one("SELECT 1 FROM decision d JOIN rule r ON r.id = d.rule_id WHERE r.run_id = %s LIMIT 1", [run_id]):
        sys.exit("Somebody has already decided on rules of this run")
    seed = db.one("SELECT config FROM run WHERE id = %s", [run_id])["config"].get("seed", 1)
    jobs = db.all(
        "SELECT j.* FROM job j JOIN code_unit u ON u.id = j.unit_id "
        "WHERE j.run_id = %s AND (u.name = ANY(%s) OR %s) ORDER BY j.id",
        [run_id, only, not only],
    )
    db.close()
    if not trial.is_awake():
        sys.exit("The test database does not answer")
    with ProcessPoolExecutor(AT_ONCE) as pool:
        done = pool.map(one_function, jobs, repeat(seed), repeat(settings.database_url), repeat(trial.url))
        for line in done:
            print(line, flush=True)


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2:])

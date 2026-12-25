"""Keep the code_unit table in step with the catalogue, and mark rules of changed code as stale."""

from collections.abc import Callable

from app.db import Database, audit
from core.harness import content_hash, harnesses, load_harnesses, source_text, units
from scripts.fetch_adempiere import COMMIT


def sync_units(db: Database) -> dict[str, int]:
    """Row id of the current version of each unit. Old versions stay, because old rules point to them."""
    ids = {}
    with db.tx() as tx:
        for name, unit in units().items():
            harness = harnesses().get(name)
            row = tx.execute(
                "INSERT INTO code_unit "
                "(name, kind, source_path, commit_sha, source_text, content_hash, harness_hash) "
                "VALUES (%s, %s, %s, %s, %s, %s, %s) ON CONFLICT (name, content_hash) "
                "DO UPDATE SET harness_hash = excluded.harness_hash, commit_sha = excluded.commit_sha "
                "RETURNING id",
                [name, unit["kind"], unit["path"], COMMIT, source_text(unit["path"]),
                 content_hash(name), harness.digest if harness else None],
            ).fetchone()  # fmt: skip
            ids[name] = row["id"]
        for name, unit in units().items():
            for callee in unit.get("needs", []):
                tx.execute("INSERT INTO unit_call VALUES (%s, %s) ON CONFLICT DO NOTHING", [ids[name], ids[callee]])
        stale = tx.execute(
            "UPDATE rule SET status = 'stale' FROM code_unit u WHERE u.id = rule.unit_id "
            "AND rule.status = 'approved' AND NOT (u.id = ANY(%s)) RETURNING rule.id",
            [list(ids.values())],
        ).fetchall()
        for row in stale:
            audit(tx, "praman", "rule stale", rule_id=row["id"])
    return ids


def check_units(db: Database, ids: dict[str, int], check: Callable) -> None:
    """Run preflight for every unit and store the result. check(harness) gives a problem or None."""
    good, bad = load_harnesses()
    for name, unit_id in ids.items():
        problem = bad.get(name) or check(good[name])
        db.run(
            "INSERT INTO preflight (unit_id, problem) VALUES (%s, %s) "
            "ON CONFLICT (unit_id) DO UPDATE SET problem = excluded.problem, checked_at = now()",
            [unit_id, problem],
        )

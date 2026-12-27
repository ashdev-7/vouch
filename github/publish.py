"""Put approved rules into one pull request (PRD 15). Only a click by a logged-in person starts this."""

from app.db import Database, audit
from core.evidence_key import is_current
from core.values import from_json
from github.api import GitHub
from github.files import oracle_verified, readme, rule_file, slug, test_file
from jobs.evidence import input_of


class NothingApproved(Exception):
    pass


def publish(db: Database, github: GitHub, run_id, user: dict) -> str:
    """The address of the pull request. Repeating it gives the same one."""
    # The lock makes a second click wait, so that it finds the first one's pull request.
    with db.tx() as tx:
        run = tx.execute("SELECT * FROM run WHERE id = %s FOR UPDATE", [run_id]).fetchone()
        if run is None or run["status"] not in ("ready", "published"):
            raise NothingApproved("This run has not finished")
        if run["pr_url"]:
            return run["pr_url"]
        rules = tx.execute(
            "SELECT r.*, u.name AS unit, u.source_path, u.commit_sha, u.source_text, d.reason, d.decided_at, "
            "coalesce(w.config->>'tested_on', 'an unnamed database') AS tested_on, "
            "NOT EXISTS (SELECT 1 FROM rule_attempt ra JOIN attempt t ON t.id = ra.attempt_id "
            "  WHERE ra.rule_id = r.id AND t.database IS DISTINCT FROM 'oracle') AS all_oracle, "
            "a.username, a.role, c.tool, c.name AS claim_name "
            "FROM rule r JOIN run w ON w.id = r.run_id LEFT JOIN claim c ON c.id = r.claim_id "
            "JOIN code_unit u ON u.id = r.unit_id "
            "JOIN decision d ON d.rule_id = r.id AND d.outcome = 'approved' JOIN app_user a ON a.id = d.decided_by "
            "WHERE r.run_id = %s AND r.status = 'approved' ORDER BY u.name, r.title",
            [run_id],
        ).fetchall()
        if not rules:
            raise NothingApproved("No rule is approved yet, so there is nothing to publish")
        if old := sum(not is_current(rule) for rule in rules):
            raise NothingApproved(f"The program or our tests changed after {old} of these approvals. Test them again")
        audit(db, user["username"], "publish started", run_id, rules=len(rules))
        branch = f"vouch/run-{str(run_id)[:8]}"
        url = github.find_pull(branch)
        if url is None:
            files = build_files(tx, run, rules)
            count = f"{len(rules)} approved rule{'s' if len(rules) > 1 else ''}"
            main = github.commit_files(branch, files, f"Add {count} from run {str(run_id)[:8]}")
            url = github.open_pull(branch, main, f"Vouch: {count}", files["README.md"])
        tx.execute("UPDATE run SET pr_url = %s, status = 'published' WHERE id = %s", [url, run_id])
        audit(tx, user["username"], "publish finished", run_id, url=url, rules=len(rules))
        return url


def build_files(tx, run: dict, rules: list[dict]) -> dict[str, str]:
    counts = tx.execute(
        "SELECT status, count(*) AS n FROM rule r WHERE run_id = %s "
        "AND NOT EXISTS (SELECT 1 FROM rule c WHERE c.parent_id = r.id) GROUP BY status",
        [run["id"]],
    ).fetchall()
    gaps = tx.execute(
        "SELECT g.*, u.name FROM gap g JOIN code_unit u ON u.id = g.unit_id WHERE g.run_id = %s ORDER BY g.id",
        [run["id"]],
    ).fetchall()
    files = {
        "README.md": readme(run, {c["status"]: c["n"] for c in counts}, gaps, all(oracle_verified(r) for r in rules))
    }
    for rule in rules:
        name = f"{rule['unit']}/{slug(rule['title'], rule['id'])}"
        files[f"rules/{name}.md"] = rule_file(rule)
        files[f"tests/{name}.json"] = test_file(rule, matching_cases(tx, rule["id"]))
    return files


def matching_cases(tx, rule_id) -> list[tuple[dict, object]]:
    """In the order they were tried: the normal case, then the boundaries of the rule, then the rest."""
    rows = tx.execute(
        "SELECT a.input, ra.expected FROM rule_attempt ra JOIN attempt a ON a.id = ra.attempt_id "
        "WHERE ra.rule_id = %s AND ra.verdict = 'match' ORDER BY a.id LIMIT 20",
        [rule_id],
    ).fetchall()
    found = []
    for row in rows:
        env, today = input_of(row)
        found.append((env | {"today": today}, from_json(row["expected"])))
    return found

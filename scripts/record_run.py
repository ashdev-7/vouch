"""Save a finished run for replay, or load the saved one.

Usage: python scripts/record_run.py save <run id> "Oracle Free 23 in GitHub Actions"
       python scripts/record_run.py load
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.auth import seed_users
from app.config import load
from app.db import Database
from jobs.replay import FILE, export_run, load_run
from jobs.units import sync_units


def main() -> None:
    settings = load()
    db = Database(settings.database_url)
    db.open()
    if sys.argv[1] == "save":
        data = export_run(db, sys.argv[2], sys.argv[3])
        FILE.parent.mkdir(parents=True, exist_ok=True)
        FILE.write_text(json.dumps(data, default=str, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
        print(f"{len(data['rules'])} rules and {len(data['attempts'])} attempts saved to {FILE}")
    elif not FILE.exists():
        print("There is no recorded run yet")
    else:
        seed_users(db, settings)
        engineer = db.one("SELECT id FROM app_user WHERE role = 'engineer'")
        if engineer is None:
            sys.exit("DEMO_ENGINEER_PASSWORD is missing")
        new = load_run(db, json.loads(FILE.read_text(encoding="utf-8")), sync_units(db), engineer["id"])
        print("Recorded run loaded" if new else "The recorded run is already there")
    db.close()


if __name__ == "__main__":
    main()

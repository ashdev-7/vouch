"""Run the app without Oracle and without an AI key, to work on the pages.

Uses ADempiere's PostgreSQL functions and a hand-written AI answer. Every page says so.
Usage: python scripts/dev_server.py   (needs DATABASE_URL and TRIAL_POSTGRES_URL)
"""

import os
import secrets
import sys
from pathlib import Path

import uvicorn

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from app.config import Settings
from app.main import create_app
from postgres.access import PostgresAccess
from scripts.migrate import migrate
from tests.conftest import SAVED, FakeAi


class Repeating(FakeAi):
    """Gives the same answers for ever. Only invoiceDiscount gets rules that make sense."""

    def create(self, **request):
        text = request["messages"][0]["content"]
        kind = "repair" if "<failing_cases>" in text else "translate" if "<rules>" in text else "extract"
        self.answers = [SAVED[kind]]
        return super().create(**request)


def main() -> None:
    url = os.environ["DATABASE_URL"]
    migrate(url)
    engineer, approver = secrets.token_urlsafe(9), secrets.token_urlsafe(9)
    settings = Settings("dev", secrets.token_hex(32), url, engineer_password=engineer, approver_password=approver)
    print(f"Sign in as engineer with {engineer}, or as approver with {approver}", flush=True)
    app = create_app(settings, PostgresAccess(os.environ["TRIAL_POSTGRES_URL"]), Repeating())
    uvicorn.run(app, host="127.0.0.1", port=8000, access_log=False)


if __name__ == "__main__":
    main()

"""Create the two sandbox users with the fewest rights that work (PRD 12.2).

Run once per database with an admin login: SYSTEM in Docker and CI, ADMIN on Oracle Cloud.
Needs ORACLE_DSN, ORACLE_ADMIN_USER, ORACLE_ADMIN_PASSWORD, ORACLE_OWNER_PASSWORD, ORACLE_PASSWORD.
"""

import os
import sys
from pathlib import Path

import oracledb

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from oracle.sql import allow, give_space, set_user

OWNER_RIGHTS = ("CREATE SESSION", "CREATE TABLE", "CREATE VIEW", "CREATE PROCEDURE", "CREATE SEQUENCE")


def ensure_user(cursor, name: str, password: str, rights: tuple[str, ...]) -> None:
    cursor.execute("SELECT COUNT(*) FROM all_users WHERE username = :1", [name])
    cursor.execute(set_user(name, password, exists=bool(cursor.fetchone()[0])))
    cursor.execute(allow(rights, name))


def main() -> None:
    env = os.environ
    with (
        oracledb.connect(
            user=env["ORACLE_ADMIN_USER"], password=env["ORACLE_ADMIN_PASSWORD"], dsn=env["ORACLE_DSN"]
        ) as connection,
        connection.cursor() as cursor,
    ):
        ensure_user(cursor, "VOUCH_OWNER", env["ORACLE_OWNER_PASSWORD"], OWNER_RIGHTS)
        ensure_user(cursor, "VOUCH_RUN", env["ORACLE_PASSWORD"], ("CREATE SESSION",))
        cursor.execute(
            "SELECT property_value FROM database_properties WHERE property_name = 'DEFAULT_PERMANENT_TABLESPACE'"
        )
        cursor.execute(give_space("VOUCH_OWNER", cursor.fetchone()[0]))
    print("VOUCH_OWNER and VOUCH_RUN are ready")


if __name__ == "__main__":
    main()

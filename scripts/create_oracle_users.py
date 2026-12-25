"""Create the two sandbox users with the fewest rights that work (PRD 12.2).

Run once per database with an admin login: SYSTEM in Docker and CI, ADMIN on Oracle Cloud.
Needs ORACLE_DSN, ORACLE_ADMIN_USER, ORACLE_ADMIN_PASSWORD, ORACLE_OWNER_PASSWORD, ORACLE_PASSWORD.
"""

import os
import re

import oracledb

OWNER_RIGHTS = "CREATE SESSION, CREATE TABLE, CREATE VIEW, CREATE PROCEDURE, CREATE SEQUENCE"


def ensure_user(cursor, name: str, password: str, rights: str) -> None:
    if not re.fullmatch(r"[A-Za-z0-9_#]{12,60}", password):
        raise ValueError(f"password for {name} must be 12 to 60 letters, digits, _ or #")
    cursor.execute("SELECT COUNT(*) FROM all_users WHERE username = :1", [name])
    verb = "ALTER" if cursor.fetchone()[0] else "CREATE"
    cursor.execute(f'{verb} USER {name} IDENTIFIED BY "{password}"')
    cursor.execute(f"GRANT {rights} TO {name}")


def main() -> None:
    env = os.environ
    with (
        oracledb.connect(
            user=env["ORACLE_ADMIN_USER"], password=env["ORACLE_ADMIN_PASSWORD"], dsn=env["ORACLE_DSN"]
        ) as connection,
        connection.cursor() as cursor,
    ):
        ensure_user(cursor, "PRAMAN_OWNER", env["ORACLE_OWNER_PASSWORD"], OWNER_RIGHTS)
        ensure_user(cursor, "PRAMAN_RUN", env["ORACLE_PASSWORD"], "CREATE SESSION")
        cursor.execute(
            "SELECT property_value FROM database_properties "
            "WHERE property_name = 'DEFAULT_PERMANENT_TABLESPACE'"
        )
        tablespace = cursor.fetchone()[0]
        cursor.execute(f"ALTER USER PRAMAN_OWNER QUOTA 200M ON {tablespace}")
    print("PRAMAN_OWNER and PRAMAN_RUN are ready")


if __name__ == "__main__":
    main()

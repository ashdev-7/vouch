"""Build the Oracle sandbox: tables, rows, base copies, shims, units, views and grants.

Usage: python scripts/build_sandbox.py            (needs ORACLE_DSN, ORACLE_OWNER_PASSWORD)
       python scripts/build_sandbox.py --dry-run  (writes .cache/sandbox.sql, needs no database)
"""

import argparse
import os
import re
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import catalog
from scripts.sources import ROOT, statements

OWNER, RUNNER = "PRAMAN_OWNER", "PRAMAN_RUN"


def oracle_type(column: catalog.Column) -> str:
    if column.type == "ID":
        return "NUMBER(10)"
    if column.type == "VARCHAR":
        return f"VARCHAR2({column.size} CHAR)"
    if column.type == "CHAR":
        return f"CHAR({column.size})"
    if column.type == "TIMESTAMP":
        return "DATE"
    if column.type == "DECIMAL":
        return f"NUMBER({column.size})" if column.size else "NUMBER"
    if column.type in ("CLOB", "BLOB"):
        return column.type
    raise ValueError(f"unknown type {column.type} for {column.name}")


def create_table(table: str) -> str:
    """Keeps the primary key and simple defaults. Foreign keys, checks and NOT NULL are left out."""
    lines = []
    for column in catalog.model()[table]:
        default = ""
        if column.default == "CURRENT_TIMESTAMP":
            default = " DEFAULT SYSDATE"
        elif column.default is not None:
            numeric = column.type in ("ID", "DECIMAL")
            default = f" DEFAULT {column.default}" if numeric else f" DEFAULT '{column.default}'"
        lines.append(f"  {column.name} {oracle_type(column)}{default}")
    key = catalog.key_column(table)
    lines.append(f"  CONSTRAINT PK_{table} PRIMARY KEY ({key})")
    return f"CREATE TABLE {table} (\n" + ",\n".join(lines) + "\n)"


def insert_row(table: str, row: dict) -> tuple[str, dict]:
    known = {c.name for c in catalog.model()[table]}
    if unknown := set(row) - known:
        raise ValueError(f"{table}: unknown columns {sorted(unknown)}")
    names = list(row)
    marks = ", ".join(f":{i}" for i in range(1, len(names) + 1))
    return f"INSERT INTO {table} ({', '.join(names)}) VALUES ({marks})", row  # noqa: S608 (allowlisted)


def objects() -> list[tuple[str, str]]:
    """(name, CREATE statement) for shims, helpers, units and views, in an order that compiles."""
    spec = catalog.units()
    units = {u["name"]: u for u in spec["units"]}
    shims = {}
    for sql in statements((catalog.CATALOG / "shims.sql").read_text(encoding="utf-8")):
        create = sql[sql.index("CREATE") :]
        shims[re.search(r"FUNCTION (\w+)", create).group(1)] = create
    done: dict[str, str] = {}

    def add(name: str) -> None:
        if name in done:
            return
        if name in shims:
            done[name] = shims[name]
            return
        item = units.get(name) or spec["helpers"].get(name) or spec["views"].get(name)
        for need in ("shims", "helpers", "needs", "views"):
            for other in item.get(need, []):
                add(other)
        done[name] = catalog.object_sql(item["path"])

    for name in units:
        add(name)
    return list(done.items())


def grants() -> list[str]:
    spec = catalog.units()
    result = [f"GRANT EXECUTE ON {u['name']} TO {RUNNER}" for u in spec["units"]]
    for table in catalog.needed_tables():
        result.append(f"GRANT SELECT, INSERT, UPDATE, DELETE ON {table} TO {RUNNER}")
        result.append(f"GRANT SELECT ON PB_{table} TO {RUNNER}")
    return result


def drop_everything(cursor) -> None:
    cursor.execute(
        "SELECT object_type, object_name FROM user_objects "
        "WHERE object_type IN ('VIEW', 'FUNCTION', 'PROCEDURE', 'TABLE') ORDER BY 1, 2"
    )
    for kind, name in cursor.fetchall():
        tail = " CASCADE CONSTRAINTS PURGE" if kind == "TABLE" else ""
        cursor.execute(f'DROP {kind} "{name}"{tail}')


def build(connection, today: date) -> list[str]:
    """Rebuild the owner schema. Returns compile errors; an empty list means every object is valid."""
    cursor = connection.cursor()
    cursor.execute("SELECT user FROM dual")
    if (user := cursor.fetchone()[0]) != OWNER:
        raise RuntimeError(f"refusing to rebuild the schema of {user}; expected {OWNER}")
    drop_everything(cursor)
    cursor.execute("ALTER SESSION SET PLSQL_OPTIMIZE_LEVEL = 1")
    cursor.execute("ALTER SESSION SET PLSQL_CODE_TYPE = INTERPRETED")
    for table in catalog.needed_tables():
        cursor.execute(create_table(table))
    for table, rows in catalog.base_rows().items():
        for row in rows.values():
            sql, values = insert_row(table, row)
            cursor.execute(sql, [catalog.resolve(v, today) for v in values.values()])
    connection.commit()
    for table in catalog.needed_tables():
        cursor.execute(f"CREATE TABLE PB_{table} AS SELECT * FROM {table}")  # noqa: S608
    for _, sql in objects():
        cursor.execute(sql)
    for sql in grants():
        cursor.execute(sql)
    cursor.execute("SELECT name, type, line, text FROM user_errors ORDER BY name, sequence")
    errors = [f"{name} ({kind}) line {line}: {text.strip()}" for name, kind, line, text in cursor]
    cursor.execute("SELECT object_type, object_name FROM user_objects WHERE status <> 'VALID'")
    return errors + [f"{kind} {name} is not valid" for kind, name in cursor]


def script(today: date) -> str:
    """The same build as readable SQL, for review."""
    parts = [create_table(t) + ";" for t in catalog.needed_tables()]
    for table, rows in catalog.base_rows().items():
        for row in rows.values():
            sql, values = insert_row(table, row)
            shown = {k: str(catalog.resolve(v, today)) for k, v in values.items()}
            parts.append(f"{sql};  -- {shown}")
    parts += [f"CREATE TABLE PB_{t} AS SELECT * FROM {t};" for t in catalog.needed_tables()]  # noqa: S608
    parts += [sql + "\n/" for _, sql in objects()]
    return "\n\n".join(parts + [g + ";" for g in grants()]) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    if parser.parse_args().dry_run:
        target = ROOT / ".cache" / "sandbox.sql"
        target.write_text(script(date.today()), encoding="utf-8")
        print(f"{len(catalog.needed_tables())} tables and {len(objects())} objects written to {target}")
        return
    import oracledb

    password = os.environ["ORACLE_OWNER_PASSWORD"]
    with oracledb.connect(user=OWNER, password=password, dsn=os.environ["ORACLE_DSN"]) as connection:
        with connection.cursor() as cursor:
            cursor.execute("SELECT TRUNC(SYSDATE) FROM dual")
            today = cursor.fetchone()[0].date()
        errors = build(connection, today)
    if errors:
        sys.exit("The sandbox has errors:\n" + "\n".join(errors))
    print(f"Sandbox ready: {len(catalog.needed_tables())} tables, {len(objects())} objects, all valid")


if __name__ == "__main__":
    main()

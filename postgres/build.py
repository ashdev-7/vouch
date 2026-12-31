"""Create ADempiere's tables and PostgreSQL functions in an empty database, and a user with few rights to run them."""

import re
import secrets

import psycopg
from psycopg import sql
from psycopg.conninfo import make_conninfo

from core import harness as catalog
from core.names import plain
from core.rows import base_rows, needed_tables, object_sql
from core.sources import CACHE, clean

MARKER = "vouch_sandbox_marker"  # says that Vouch made this database and may wipe it
HELPERS = ("getDate", "trunc", "addDays", "daysBetween", "round", "charAt", "firstOf")
FILES = {
    "currencyRound": "C_Currency_Round", "nextBusinessDay": "nextBusinessDay",
    "paymentTermDiscount": "C_PaymentTerm_Discount", "invoiceDiscount": "C_Invoice_Discount",
    "paymentTermDueDate": "C_PaymentTerm_DueDate", "acctBalance": "Acct_Balance",
    "nextID": "nextID", "nextidfunc": "nextIDFunc", "paymentTermDueDays": "C_PaymentTerm_DueDays",
    "currencyRate": "C_Currency_Rate", "currencyConvert": "C_Currency_Convert",
    "invoicePaid": "C_Invoice_Paid", "paymentAllocated": "C_Payment_Allocated",
    "invoiceOpen": "C_Invoice_Open", "paymentAvailable": "C_Payment_Available",
}  # fmt: skip
TYPES = {"ID": "numeric(10)", "TIMESTAMP": "timestamptz", "CLOB": "text", "BLOB": "bytea"}
# ADempiere's own add_months does not move a month end to a month end, as Oracle does.
ADD_MONTHS = """CREATE FUNCTION add_months(d timestamptz, months numeric) RETURNS date LANGUAGE sql AS $$
    SELECT CASE WHEN d::date = (date_trunc('month', d) + interval '1 month - 1 day')::date
    THEN (date_trunc('month', d) + make_interval(months => months::int + 1) - interval '1 day')::date
    ELSE (d + make_interval(months => months::int))::date END $$"""


def build(url: str) -> str:
    """Rebuild everything. Gives the address for running the code, with a new password known only to this process."""
    with psycopg.connect(url, options="-c timezone=UTC") as db:
        today = db.execute("SELECT current_date").fetchone()[0]
        if db.execute("SELECT to_regclass('public.schema_migration')").fetchone()[0]:
            raise ValueError("this is the database of the app itself, so it was not wiped")
        _only_ours(db)
        db.execute("DROP SCHEMA public CASCADE")
        db.execute("CREATE SCHEMA public")
        db.execute(f"CREATE TABLE {MARKER} (made_by_vouch boolean)")
        db.execute("DO $$ BEGIN CREATE ROLE adempiere; EXCEPTION WHEN duplicate_object THEN NULL; END $$")
        _tables(db, today)
        _functions(db)
        return _runner(db, url)


def _only_ours(db: psycopg.Connection) -> None:
    """Only an empty database, or one that an earlier build marked, may be wiped."""
    if db.execute("SELECT to_regclass(%s)", [f"public.{MARKER}"]).fetchone()[0]:
        return
    kinds = "('r', 'p', 'v', 'm', 'f')"  # tables and views of any sort
    count = f"SELECT count(*) FROM pg_class WHERE relnamespace = to_regnamespace('public') AND relkind IN {kinds}"  # noqa: S608
    if tables := db.execute(count).fetchone()[0]:
        raise ValueError(f"{db.info.dbname} holds {tables} table(s) that Vouch did not make, so it was not wiped")


def _file(name: str) -> str:
    # Two files change the search path, which would put their functions in another schema.
    text = clean((CACHE / "postgresql" / name).read_bytes())[0]
    return re.sub(r"(?im)^SET search_path.*$", "", text)


def _tables(db: psycopg.Connection, today) -> None:
    """Names come from the model file and our own harness files, never from a user."""
    for table in needed_tables():
        columns = []
        for c in catalog.model()[table]:
            kind = TYPES.get(c.type) or (f"numeric({c.size})" if c.size else "numeric")
            kind = f"varchar({c.size})" if c.type == "VARCHAR" else kind
            kind = f"char({c.size})" if c.type == "CHAR" else kind
            default = "now()" if c.default == "CURRENT_TIMESTAMP" else f"'{c.default}'"
            columns.append(f"{plain(c.name)} {kind}" + (f" DEFAULT {default}" if c.default else ""))
        db.execute(f"CREATE TABLE {plain(table)} ({', '.join(columns)}, PRIMARY KEY ({catalog.key_column(table)}))")
    for table, rows in base_rows().items():
        for row in rows.values():
            marks = ", ".join(["%s"] * len(row))
            values = [catalog.resolve(v, today) for v in row.values()]
            db.execute(f"INSERT INTO {plain(table)} ({', '.join(map(plain, row))}) VALUES ({marks})", values)  # noqa: S608


def _functions(db: psycopg.Connection) -> None:
    for name in HELPERS:
        db.execute(_file(f"functions/{name}.sql"))
    db.execute(_file("operators.sql"))
    db.execute(ADD_MONTHS)
    for view in catalog.catalogue()["views"].values():
        text = object_sql(view["path"]).replace("cast(null as number)", "cast(null as numeric)")
        if "paymentTermDueDate" in text:
            db.execute(_file("functions/C_PaymentTerm_DueDate.sql"))
        db.execute(text)
    for file in FILES.values():
        db.execute(_file(f"functions/{file}.sql"))


def _runner(db: psycopg.Connection, url: str) -> str:
    """A user that may read and change rows, and nothing else."""
    name, password = f"{db.info.dbname}_run", secrets.token_urlsafe(24)
    role = sql.Identifier(name)
    if not db.execute("SELECT 1 FROM pg_roles WHERE rolname = %s", [name]).fetchone():
        db.execute(sql.SQL("CREATE ROLE {} LOGIN").format(role))
    for line in (
        "ALTER ROLE {role} NOSUPERUSER NOCREATEDB NOCREATEROLE PASSWORD {password}",
        "REVOKE ALL ON DATABASE {database} FROM PUBLIC",
        "GRANT CONNECT ON DATABASE {database} TO {role}",
        "GRANT USAGE ON SCHEMA public TO {role}",
        "GRANT SELECT, UPDATE ON ALL TABLES IN SCHEMA public TO {role}",
    ):
        db.execute(
            sql.SQL(line).format(role=role, password=sql.Literal(password), database=sql.Identifier(db.info.dbname))
        )
    return make_conninfo(url, user=name, password=password)

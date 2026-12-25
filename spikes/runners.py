"""SPIKE: run one input against the old program, on PostgreSQL tonight and Oracle once we have it."""

import re
import sys
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from scripts import catalog
from scripts.sources import CACHE, clean

PLACE = re.compile(r"(\w+)\.(\w+)@(\w+)")
ENVIRONMENT = {942, 904, 4063, 4068, 6508, 6550, 6575, 3113, 3114, 3135, 12537, 12541}


@dataclass
class Outcome:
    kind: str  # ok, app_error, env_error or timeout
    values: dict = field(default_factory=dict)
    error: int | str | None = None
    detail: str = ""

    def same_as(self, other: "Outcome") -> bool:
        return (self.kind, self.values, self.error) == (other.kind, other.values, other.error)


def place(text: str) -> tuple[str, str, str, object]:
    """'TABLE.COLUMN@key' -> table, column, key column, key. Names must exist in the model file."""
    table, column, key = PLACE.fullmatch(text).groups()
    if column not in {c.name for c in catalog.model()[table]}:
        raise ValueError(f"unknown column {table}.{column}")
    return table, column, catalog.key_column(table), int(key)


def fits_column(variable: dict, value) -> bool:
    """A value the column would silently round or reject would make a true rule look broken."""
    if "set" not in variable or value is None:
        return True
    table, name, _, _ = place(variable["set"])
    column = next(c for c in catalog.model()[table] if c.name == name)
    if isinstance(value, int | Decimal) and column.size:
        return value == int(value) and abs(value) < 10**column.size
    return not isinstance(value, str) or len(value) <= column.size


def tidy(value):
    """One Python type per kind of value, so that results compare the same on every database."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, bool) or not isinstance(value, int | float | Decimal):
        return (value.rstrip() or None) if isinstance(value, str) else value
    return Decimal(str(value))


class PostgresRunner:
    """ADempiere's PostgreSQL port of the same functions. Evidence of the idea, not of Oracle."""

    name = "postgres"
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

    def __init__(self, url: str):
        import psycopg

        self.errors = psycopg.errors
        self.db = psycopg.connect(url, options="-c timezone=UTC -c statement_timeout=5000")

    def _file(self, name: str) -> str:
        # Two files change the search path, which would put their functions in another schema.
        text = clean((CACHE / "postgresql" / name).read_bytes())[0]
        return re.sub(r"(?im)^SET search_path.*$", "", text)

    def build(self, today: date) -> None:
        run = self.db.execute
        run("DROP SCHEMA public CASCADE")
        run("CREATE SCHEMA public")
        run("DO $$ BEGIN CREATE ROLE adempiere; EXCEPTION WHEN duplicate_object THEN NULL; END $$")
        for table in catalog.needed_tables():
            columns = []
            for c in catalog.model()[table]:
                kind = self.TYPES.get(c.type) or (f"numeric({c.size})" if c.size else "numeric")
                kind = f"varchar({c.size})" if c.type == "VARCHAR" else kind
                kind = f"char({c.size})" if c.type == "CHAR" else kind
                default = "now()" if c.default == "CURRENT_TIMESTAMP" else f"'{c.default}'"
                columns.append(f"{c.name} {kind}" + (f" DEFAULT {default}" if c.default else ""))
            run(f"CREATE TABLE {table} ({', '.join(columns)}, PRIMARY KEY ({catalog.key_column(table)}))")
        for table, rows in catalog.base_rows().items():
            for row in rows.values():
                marks = ", ".join(["%s"] * len(row))
                values = [catalog.resolve(v, today) for v in row.values()]
                run(f"INSERT INTO {table} ({', '.join(row)}) VALUES ({marks})", values)
        for name in ("getDate", "trunc", "addDays", "daysBetween", "round", "charAt", "firstOf"):
            run(self._file(f"functions/{name}.sql"))
        run(self._file("operators.sql"))
        # ADempiere's own add_months does not move a month end to a month end, as Oracle does.
        run("""CREATE FUNCTION add_months(d timestamptz, months numeric) RETURNS date LANGUAGE sql AS $$
            SELECT CASE WHEN d::date = (date_trunc('month', d) + interval '1 month - 1 day')::date
            THEN (date_trunc('month', d) + make_interval(months => months::int + 1) - interval '1 day')::date
            ELSE (d + make_interval(months => months::int))::date END $$""")
        for view in catalog.units()["views"].values():
            sql = catalog.object_sql(view["path"]).replace("cast(null as number)", "cast(null as numeric)")
            if "paymentTermDueDate" in sql:
                run(self._file("functions/C_PaymentTerm_DueDate.sql"))
            run(sql)
        for file in self.FILES.values():
            run(self._file(f"functions/{file}.sql"))
        self.db.commit()

    def today(self) -> date:
        return self.db.execute("SELECT current_date").fetchone()[0]

    def run(self, harness: dict, values: dict) -> Outcome:
        """Set the variables, call the unit, read the results, roll back."""
        cast = {"number": "numeric", "date": "timestamptz", "text": "varchar"}
        if harness["unit"] == "nextidfunc":
            cast["number"] = "integer"
        try:
            for name, variable in harness["variables"].items():
                if "set" in variable:
                    table, column, key_name, key = place(variable["set"])
                    self.db.execute(
                        f"UPDATE {table} SET {column} = %s WHERE {key_name} = %s", [values[name], key]
                    )
            marks, args = [], []
            for value in harness["call"]["args"].values():
                kind = "number"
                if isinstance(value, str) and value.startswith("$"):
                    kind, value = harness["variables"][value[1:]]["type"], values[value[1:]]
                marks.append(f"%s::{cast[kind]}")
                args.append(value)
            name = harness["call"]["function"]
            result = self.db.execute(f"SELECT {name}({', '.join(marks)})", args).fetchone()[0]
            seen = {}
            for target, spec in harness["observe"].items():
                if spec["from"] == "return":
                    seen[target] = tidy(result)
                else:
                    table, column, key_name, key = place(spec["from"])
                    row = self.db.execute(
                        f"SELECT {column} FROM {table} WHERE {key_name} = %s", [key]
                    ).fetchone()
                    seen[target] = tidy(row[0])
            return Outcome("ok", seen)
        except self.errors.QueryCanceled:
            return Outcome("timeout")
        except (self.errors.SyntaxErrorOrAccessRuleViolation, self.errors.OperationalError) as error:
            return Outcome("env_error", error=error.sqlstate, detail=str(error))
        except self.errors.Error as error:
            return Outcome("app_error", error=error.sqlstate, detail=str(error))
        finally:
            self.db.rollback()


class OracleRunner:
    """The real thing. Rollback units roll back; restore units are restored from PB_ copies."""

    name = "oracle"

    def __init__(self, user: str, password: str, dsn: str):
        import oracledb

        self.lib = oracledb
        oracledb.defaults.fetch_decimals = True
        self.db = oracledb.connect(user=user, password=password, dsn=dsn)
        self.db.call_timeout = 5000
        self.cursor = self.db.cursor()
        self.cursor.execute("ALTER SESSION SET CURRENT_SCHEMA = PRAMAN_OWNER")

    def today(self) -> date:
        self.cursor.execute("SELECT TRUNC(SYSDATE) FROM dual")
        return self.cursor.fetchone()[0].date()

    def restore(self, tables: list[str]) -> None:
        for table in tables:
            catalog.key_column(table)  # raises if the table is not in the model
            self.cursor.execute(f"DELETE FROM {table}")
            self.cursor.execute(f"INSERT INTO {table} SELECT * FROM PB_{table}")
        self.db.commit()

    def checksum(self, tables: list[str]) -> str:
        import hashlib

        digest = hashlib.sha256()
        for table in tables:
            names = [c.name for c in catalog.model()[table] if c.type not in ("CLOB", "BLOB")]
            self.cursor.execute(
                f"SELECT {', '.join(names)} FROM {table} ORDER BY {catalog.key_column(table)}"
            )
            for row in self.cursor:
                digest.update(repr((table, [str(v) for v in row])).encode())
        return digest.hexdigest()

    def run(self, harness: dict, values: dict) -> Outcome:
        restoring = harness["reset"] == "restore"
        try:
            if restoring:
                self.restore(harness["tables"])
            outcome = self._attempt(harness, values, commit_first=restoring)
        except self.lib.Error as error:
            info = error.args[0]
            code = getattr(info, "code", 0)
            kind = "app_error"
            if code == 1013 or "DPY-4024" in str(info) or "DPI-1067" in str(info):
                kind = "timeout"
            elif code in ENVIRONMENT or str(info).startswith("DPY"):
                kind = "env_error"
            outcome = Outcome(kind, error=code, detail=str(info))
        self.db.rollback()
        if restoring:
            self.restore(harness["tables"])
        return outcome

    def _attempt(self, harness: dict, values: dict, commit_first: bool) -> Outcome:
        kinds = {"number": Decimal, "date": self.lib.DB_TYPE_DATE, "text": str}
        for name, variable in harness["variables"].items():
            if "set" in variable:
                table, column, key_name, key = place(variable["set"])
                sql = f"UPDATE {table} SET {column} = :1 WHERE {key_name} = :2"
                self.cursor.execute(sql, [values[name], key])
        if commit_first:
            self.db.commit()
        call = harness["call"]
        args = {}
        for name, value in call["args"].items():
            is_variable = isinstance(value, str) and value.startswith("$")
            args[name] = values[value[1:]] if is_variable else value
        outs = {name: self.cursor.var(kinds[kind]) for name, kind in call.get("out", {}).items()}
        result = None
        if "function" in call:
            kind = next(s["type"] for s in harness["observe"].values() if s["from"] == "return")
            result = self.cursor.callfunc(call["function"], kinds[kind], keyword_parameters=args)
        else:
            self.cursor.callproc(call["procedure"], keyword_parameters=args | outs)
        seen = {}
        for target, spec in harness["observe"].items():
            if spec["from"] == "return":
                seen[target] = tidy(result)
            elif spec["from"].startswith("out."):
                seen[target] = tidy(outs[spec["from"][4:]].getvalue())
            else:
                table, column, key_name, key = place(spec["from"])
                self.cursor.execute(f"SELECT {column} FROM {table} WHERE {key_name} = :1", [key])
                seen[target] = tidy(self.cursor.fetchone()[0])
        return Outcome("ok", seen)

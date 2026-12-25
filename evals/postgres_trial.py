"""The same interface as oracle/sandbox.py, on ADempiere's PostgreSQL port of the functions.

For development without Oracle, and for tests. Its results say nothing certain about Oracle, so anything
made with it is labelled. The product never uses it.
"""

import re
import time
from datetime import date

import psycopg
from psycopg import errors

from core import harness as catalog
from core.harness import Harness, place
from core.judge import Outcome, SandboxFault
from core.sources import CACHE, clean
from core.values import tidy


class PostgresSandbox:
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

    def __init__(self, url: str, harness: Harness | None = None):
        self.harness = harness
        self.db = psycopg.connect(url, options="-c timezone=UTC -c statement_timeout=5000")

    def close(self) -> None:
        self.db.close()

    def verify(self) -> None:
        """Rollback is the only reset here, and PostgreSQL guarantees it."""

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
        for view in catalog.catalogue()["views"].values():
            sql = catalog.object_sql(view["path"]).replace("cast(null as number)", "cast(null as numeric)")
            if "paymentTermDueDate" in sql:
                run(self._file("functions/C_PaymentTerm_DueDate.sql"))
            run(sql)
        for file in self.FILES.values():
            run(self._file(f"functions/{file}.sql"))
        self.db.commit()

    def today(self) -> date:
        return self.db.execute("SELECT current_date").fetchone()[0]

    def run(self, env: dict, _today: date) -> Outcome:
        """Set the variables, call the unit, read the results, roll back."""
        harness, start = self.harness, time.perf_counter()
        cast = {"number": "numeric", "date": "timestamptz", "text": "varchar"}
        if harness.unit == "nextidfunc":
            cast["number"] = "integer"
        try:
            for name, variable in harness.variables.items():
                if variable.set:
                    table, column, key_name, key = place(variable.set)
                    sql = f"UPDATE {table} SET {column.name} = %s WHERE {key_name} = %s"
                    self.db.execute(sql, [env[name], key])
            marks, args = [], []
            for value in harness.call.args.values():
                kind = "number"
                if isinstance(value, str) and value.startswith("$"):
                    kind, value = harness.variables[value[1:]].type, env[value[1:]]
                marks.append(f"%s::{cast[kind]}")
                args.append(value)
            row = self.db.execute(f"SELECT {harness.call.function}({', '.join(marks)})", args).fetchone()
            seen = {}
            for target, spec in harness.observe.items():
                if spec.from_ == "return":
                    seen[target] = tidy(row[0])
                else:
                    table, column, key_name, key = place(spec.from_)
                    sql = f"SELECT {column.name} FROM {table} WHERE {key_name} = %s"
                    seen[target] = tidy(self.db.execute(sql, [key]).fetchone()[0])
            return Outcome("ok", seen, duration_ms=round((time.perf_counter() - start) * 1000))
        except errors.QueryCanceled:
            return Outcome("timeout")
        except (errors.SyntaxErrorOrAccessRuleViolation, errors.OperationalError) as error:
            raise SandboxFault(str(error)) from error
        except errors.Error as error:
            # PostgreSQL has no ORA numbers. 20000 stands for "the program raised an error".
            return Outcome("app_error", error=20000, detail=str(error).splitlines()[0])
        finally:
            self.db.rollback()


class TrialAccess:
    """Lets the web app run on the trial database during development. Every page says so."""

    warning = "Development mode: these results come from ADempiere's PostgreSQL functions, not from Oracle"

    def __init__(self, url: str):
        self.url = url
        builder = PostgresSandbox(url)
        builder.build(builder.today())
        builder.close()

    def is_awake(self) -> bool:
        return True

    def is_valid(self, name: str) -> bool:
        return name in PostgresSandbox.FILES

    def open(self, harness: Harness) -> PostgresSandbox:
        return PostgresSandbox(self.url, harness)

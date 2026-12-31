"""What the test database is built from: tables, rows and the code itself."""

import re

from core.harness import Harness, catalogue, harnesses, key_column, place, source_text
from core.sources import blank_comments, statements


def needed_tables() -> list[str]:
    """Tables used by any harness or view. Nothing else is created."""
    found = {t for h in harnesses().values() for t in h.tables}
    found |= {t for view in catalogue()["views"].values() for t in view["tables"]}
    return sorted(found)


def base_rows() -> dict[str, dict]:
    """Rows of every harness by table and key. Two harnesses must not disagree about a row."""
    merged: dict[str, dict] = {}
    for name, harness in harnesses().items():
        for table, rows in harness.rows.items():
            for row in rows:
                key = row[key_column(table)]
                if merged.setdefault(table, {}).setdefault(key, row) != row:
                    raise ValueError(f"{name}: {table} row {key} differs from another harness")
    return merged


def object_sql(path: str) -> str:
    """The single CREATE statement in a source file, ready for a database driver.

    PL/SQL must keep its last semicolon. A view must not have one."""
    text = source_text(path)
    found = [s for s in statements(text) if re.search(r"(?i)\bcreate\b", blank_comments(s, strings=True))]
    if len(found) != 1:
        raise ValueError(f"{path}: expected one CREATE statement, found {len(found)}")
    view = re.search(r"(?i)\bcreate\s+(or\s+replace\s+)?view\b", found[0])
    return found[0].rstrip().rstrip(";") if view else found[0]


def by_row(harness: Harness, names) -> dict[tuple[str, str, int], dict[str, str]]:
    """Where these variables and spares are written: (table, key column, key) -> {name: column}."""
    found: dict[tuple[str, str, int], dict[str, str]] = {}
    for name, spot in harness.columns().items():
        if name in names:
            table, column, key_name, key = place(spot)
            found.setdefault((table, key_name, key), {})[name] = column.name
    return found

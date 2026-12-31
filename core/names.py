"""Names that are written into SQL. A value travels beside a statement, but the name of a table or column is part of
its text. Ours come from the harness files and the model file, and this makes sure that such a name is only a name."""

import re

PLAIN = re.compile(r"[A-Za-z][A-Za-z0-9_$#]{0,127}")


def plain(name: str) -> str:
    if not PLAIN.fullmatch(name):
        raise ValueError(f"not a plain name for SQL: {name!r}")
    return name

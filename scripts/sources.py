"""Clean the downloaded PL/SQL files and describe what is in them.

Line numbers everywhere in Praman refer to the text that clean() returns.
"""

import re
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / ".cache" / "adempiere"

CREATE = re.compile(
    r"\bcreate\s+(?:or\s+replace\s+)?(?:force\s+)?(function|procedure|view|package|trigger)\s+"
    r'(?:"?\w+"?\s*\.\s*)?"?(\w+)"?',
    re.IGNORECASE,
)
COMMITTING = re.compile(r"\b(commit|rollback|autonomous_transaction|execute\s+immediate)\b", re.IGNORECASE)
HIDES_ERRORS = re.compile(r"\bwhen\s+others\s+then\b(?!\s*raise)", re.IGNORECASE)


@dataclass
class SourceFile:
    path: str
    text: str
    objects: list[tuple[str, str]] = field(default_factory=list)  # (kind, name)
    problems: list[str] = field(default_factory=list)


def clean(raw: bytes) -> tuple[str, list[str]]:
    """Return the text used for line numbers, and a list of what was wrong with the file."""
    problems = []
    if raw.startswith(b"\xef\xbb\xbf"):
        problems.append("byte order mark")
        raw = raw[3:]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        problems.append("not UTF-8 (read as cp1252)")
        text = raw.decode("cp1252", errors="replace")
    if "\r" in text:
        problems.append("Windows line endings")
        text = text.replace("\r\n", "\n").replace("\r", "\n")
    if text and not text.endswith("\n"):
        problems.append("no newline at the end")
        text += "\n"
    return text, problems


def blank_comments(text: str, strings: bool = False) -> str:
    """Replace comments (and optionally strings) with spaces, keeping every line in place."""
    pattern = re.compile(r"/\*.*?\*/|--[^\n]*|'(?:[^']|'')*'", re.DOTALL)

    def blank(match: re.Match) -> str:
        if match.group().startswith("'") and not strings:
            return match.group()
        return re.sub(r"[^\n]", " ", match.group())

    return pattern.sub(blank, text)


def statements(text: str) -> list[str]:
    """Split a file on lines that contain only a slash, as SQL*Plus does."""
    parts = re.split(r"(?m)^[ \t]*/[ \t]*$", text)
    return [part.strip("\n") for part in parts if blank_comments(part).strip()]


def load(path: Path) -> SourceFile:
    text, problems = clean(path.read_bytes())
    code = blank_comments(text, strings=True)
    objects = [(m.group(1).lower(), m.group(2)) for m in CREATE.finditer(code)]
    source = SourceFile(path.relative_to(CACHE).as_posix(), text, objects, problems)

    if path.suffix != ".sql":
        problems.append("file extension in capitals")
    if objects and objects[0][1].lower() != path.stem.lower():
        problems.append("file name differs from object name")
    if len(objects) > 1:
        problems.append(f"{len(objects)} objects in one file")
    if not objects:
        problems.append("no function or procedure found")
    if re.search(r"(?im)^\s*create(\s+or\s+replace)?\s*$", code):
        problems.append("CREATE split over two lines")
    if not re.search(r"(?m)^[ \t]*/[ \t]*$", code):
        problems.append("no closing slash")
    comments = "".join(a if b == " " and a != " " else " " for a, b in zip(text, code, strict=True))
    if len(re.findall(r"(?i)\b(select|update|declare|insert|delete)\b", comments)) >= 1:
        problems.append("old SQL inside comments")
    if HIDES_ERRORS.search(code):
        problems.append("WHEN OTHERS hides errors")
    if COMMITTING.search(code):
        found = sorted({re.sub(r"\s+", " ", m.lower()) for m in COMMITTING.findall(code)})
        problems.append("controls its own transaction or dynamic SQL: " + ", ".join(found))
    return source


def oracle_files() -> list[Path]:
    """All function and procedure files, in a stable order."""
    folders = (CACHE / "oracle" / "functions", CACHE / "oracle" / "procedures")
    found = [p for folder in folders for p in folder.iterdir() if p.suffix.lower() == ".sql"]
    return sorted(found, key=lambda p: p.as_posix().lower())

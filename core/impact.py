"""Which code depends on which: read from the source itself, so nobody has to draw or maintain a map."""

import re
from dataclasses import dataclass, field
from functools import cache

from core.harness import model, units
from core.sources import CACHE, CREATE, blank_comments, load, oracle_files

DYNAMIC = re.compile(r"\bexecute\s+immediate\b|\bdbms_sql\b", re.IGNORECASE)
CALLED = re.compile(r"\b(\w++)\s*+\(")  # "++" never tries fewer letters. Without it, long text takes minutes


@dataclass
class Part:
    """A function, procedure, view or table."""

    name: str
    kind: str
    files: list[str] = field(default_factory=list)
    uses: set[str] = field(default_factory=set)  # keys of other parts
    used_by: set[str] = field(default_factory=set)
    dynamic: bool = False  # builds SQL while it runs, so links may be missing

    @property
    def tested(self) -> bool:
        """Vouch has a harness for it."""
        return self.name in units()


@cache
def parts() -> dict[str, Part]:
    """Every part by its name in capitals. Oracle does not look at the case of names."""
    found, code = {}, {}
    views = sorted(p for p in (CACHE / "oracle" / "views").iterdir() if p.suffix.lower() == ".sql")
    for path in [*oracle_files(), *views]:
        source = load(path)
        text = blank_comments(source.text, strings=True)
        kind, name = CREATE.search(text).groups()
        # Two files may define the same name for different databases. Both count.
        part = found.setdefault(name.upper(), Part(name, kind.lower()))
        part.files.append(source.path)
        part.dynamic |= bool(DYNAMIC.search(text))
        code[name.upper()] = code.get(name.upper(), "") + text
    called = {key for key, part in found.items() if part.kind != "view"}
    named = {table.upper(): table for table in model()}
    for key, text in code.items():
        words = {word.upper() for word in re.findall(r"\w+", text)}
        # A column can have the name of a function, so a function counts only if it is called
        calls = {word.upper() for word in CALLED.findall(text)}
        found[key].uses = ((calls & called) | (words & (set(found) - called))) - {key}
        for table in words & set(named):
            found.setdefault(table, Part(named[table], "table"))
            found[key].uses.add(table)
    for key, part in found.items():
        for other in part.uses:
            found[other].used_by.add(key)
    return found


def affected(key: str) -> dict[str, int]:
    """Everything that can behave differently if this part changes, with its number of steps away.

    The longest way counts, so in a drawing every arrow points forward.
    """
    everything, reached, waiting = parts(), {key}, [key]
    while waiting:
        new = everything[waiting.pop()].used_by - reached
        reached |= new
        waiting += new
    depth = {key: 0}
    for _ in reached:  # enough rounds for any chain, and an end if two parts call each other
        for name in sorted(reached - {key}):
            depth[name] = min(max(depth.get(o, 0) for o in everything[name].uses & reached) + 1, len(reached))
    return dict(sorted(depth.items(), key=lambda item: (item[1], item[0])))


WIDTH, HEIGHT, ACROSS, DOWN = 212, 34, 52, 14


def drawing(key: str) -> dict:
    """Boxes and lines for the page: the chosen part on the left, what depends on it to the right."""
    depth, columns = affected(key), {}
    for name, steps in depth.items():
        columns.setdefault(steps, []).append(name)
    tall = max(map(len, columns.values()))
    boxes = {}
    for column, steps in enumerate(sorted(columns)):
        names = columns[steps]
        top = (tall - len(names)) * (HEIGHT + DOWN) / 2
        for row, name in enumerate(names):
            boxes[name] = {
                "part": parts()[name], "x": 2 + column * (WIDTH + ACROSS), "y": 2 + top + row * (HEIGHT + DOWN),
            }  # fmt: skip
    lines = []
    for name, box in boxes.items():
        for other in sorted(parts()[name].uses & set(boxes)):
            start = boxes[other]
            lines.append((start["x"] + WIDTH, start["y"] + HEIGHT / 2, box["x"], box["y"] + HEIGHT / 2))
    return {
        "boxes": list(boxes.values()), "lines": lines, "box_width": WIDTH, "box_height": HEIGHT,
        "width": 4 + len(columns) * (WIDTH + ACROSS) - ACROSS, "height": 4 + tall * (HEIGHT + DOWN) - DOWN,
    }  # fmt: skip

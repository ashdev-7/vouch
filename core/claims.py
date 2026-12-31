"""Rules that another tool wrote, read from its file. Nothing is dropped without a reason.

Reads rules_result.json of Anthropic's code-modernization plugin (version 1.2), or any file with the same
fields under "rules".
"""

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from core.drift import OPPOSITE, directions, negation, signs
from core.harness import units

PLUGIN = "Claude Code's code-modernization plugin"
MAX_BYTES, MAX_PER_UNIT = 1_000_000, 40
SOURCE = re.compile(r"(.+?):(\d+)(?:-(\d+))?")
NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?")
PERIOD = re.compile(r"(?i)(?<![\w.])(\d++)[ -](days?|weeks?|months?|years?)\b")
RECORD = re.compile(r"\b\w*(?:_id|currency)\s*==\s*\d+")  # which row of our tests is meant. The wording cannot know
PERCENT = re.compile(r"(?i)(?<![\w.])(\d++(?:\.\d++)?+)\s*+(?:%|per\s?cent)")
NEGATIVE = re.compile(r"!=|\bnot\b|\bnull\b|(?<![\w.])0(?![\w.])|'N'|'false'")  # how a check can say "no"
FREE = {"0", "1", "2", "100"}  # needed to write "nothing", "one day later", "two decimals" and "percent"


class BadFile(Exception):
    """The message is shown to the user."""


class Card(BaseModel):
    model_config = ConfigDict(extra="ignore")

    name: str = Field(min_length=1)
    source: str
    plain: str = Field("", alias="plainEnglish")
    given: str = ""
    when: str = ""
    then: str = Field(min_length=1)
    also: str = Field("", alias="and")
    parameters: str = ""
    edges: list[str] = Field([], alias="edgeCases")
    confidence: str = "not given"
    defect: str = Field("", alias="suspectedDefect")
    question: str = Field("", alias="smeQuestion")

    def wording(self) -> str:
        parts = [("", self.plain), ("Given ", self.given), ("When ", self.when), ("Then ", self.then)]
        parts += [("And ", self.also), ("Parameters: ", self.parameters), ("Edge cases: ", "; ".join(self.edges))]
        # The defect note can say what the program really does. Without it we would call the rule wrong unfairly.
        parts += [("Suspected defect: ", self.defect), ("Open question: ", self.question)]
        return tidy("\n".join(label + text.strip() for label, text in parts if text.strip()), 4000)


@dataclass(frozen=True)
class Claim:
    unit: str
    name: str
    wording: str
    start: int
    end: int
    confidence: str


@dataclass
class Found:
    tool: str
    claims: list[Claim] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)  # one sentence each


def tidy(text: str, limit: int) -> str:
    """Without control characters, which PostgreSQL refuses and a page should not show."""
    return re.sub(r"[^\S\n]+", " ", re.sub(r"[\x00-\x08\x0b-\x1f\x7f]", "", text)).strip()[:limit]


def read_claims(data: bytes) -> Found:
    if len(data) > MAX_BYTES:
        raise BadFile("The file is larger than 1 MB")
    try:
        content = json.loads(data)
    except (ValueError, RecursionError) as error:
        raise BadFile("The file is not valid JSON") from error
    is_plugin = isinstance(content, dict) and "confirmedRules" in content
    cards = content.get("confirmedRules" if is_plugin else "rules") if isinstance(content, dict) else None
    if not isinstance(cards, list) or not cards:
        raise BadFile("The file has no rules. Use rules_result.json from the plugin")
    found = Found(PLUGIN if is_plugin else "another tool")
    by_file = {PurePosixPath(unit["path"]).name.lower(): name for name, unit in units().items()}
    counts: dict[str, int] = {}
    for number, raw in enumerate(cards, 1):
        claim = read_one(number, raw, by_file)
        if isinstance(claim, Claim):
            counts[claim.unit] = counts.get(claim.unit, 0) + 1
            if counts[claim.unit] > MAX_PER_UNIT:
                claim = f"Rule {number}: more than {MAX_PER_UNIT} rules for {claim.unit}"
        (found.claims if isinstance(claim, Claim) else found.skipped).append(claim)
    return found


def read_one(number: int, raw, by_file: dict[str, str]) -> Claim | str:
    """The claim, or why it was skipped."""
    try:
        card = Card.model_validate(raw)
    except ValidationError as error:
        where = ".".join(map(str, error.errors()[0]["loc"])) or "the rule"
        return f"Rule {number}: {where} is missing or not valid"
    name, place = tidy(card.name, 200), SOURCE.fullmatch(card.source.strip())
    if place is None:
        return f"Rule {number}, {name}: it does not cite a file and lines"
    file = PurePosixPath(place[1].replace("\\", "/")).name
    if file.lower() not in by_file:
        return f"Rule {number}, {name}: {tidy(file, 80)} is not in the catalogue"
    start, end = int(place[2][:9]), int((place[3] or place[2])[:9])
    return Claim(by_file[file.lower()], name, card.wording(), start, end, tidy(card.confidence, 20))


def doubts(wording: str, when: str, expect: str, others: Sequence[tuple[str, str]] = ()) -> list[str]:
    """Where our check may not say what the original wording says. others: the other checks made from the same wording,
    because a condition or a direction can be in any of them."""
    told = "\n".join(re.findall(r"(?m)^(?:Given|When|Then|And) .*$", wording)) or wording
    texts = [text for pair in ((when, expect), *others) for text in pair]
    check = [RECORD.sub("", re.sub(r"date'[^']*'", "", text)) for text in texts]
    used = {plain(n) for text in check for n in NUMBER.findall(text)}
    used |= {plain(part) for text in texts for day in re.findall(r"date'([\d-]+)'", text) for part in day.split("-")}
    known = {plain(n) for n in NUMBER.findall(wording)}
    known |= FREE | {plain(str(float(n) / 100)) for n in known}  # "2 percent" may become 0.02
    extra = sorted({n for n in NUMBER.findall(" ".join(check[:2])) if plain(n) not in known})
    found = [f"The check uses {n}, which the original wording does not mention" for n in extra]
    # Several checks usually mean a worked example, full of numbers that belong in no check. A period always does.
    asked = [n for n, _ in PERIOD.findall(told)] if others else NUMBER.findall(re.sub(r"\d{4}-\d\d-\d\d", "", told))
    missing = sorted(n for n in set(map(plain, asked)) if n not in used and plain(str(float(n) / 100)) not in used)
    found += [
        f"The original says {n}, and {'none of its checks does' if others else 'the check does not'}" for n in missing
    ]
    for n in PERCENT.findall(told):
        if re.search(rf"\*\s*{re.escape(n)}(?![\d.])", " ".join(texts)) and "100" not in used:
            found.append(f"The original says {n} percent, and the check uses {n} without dividing by 100")
    if (word := negation(told)) and not any(NEGATIVE.search(text) for text in texts):
        found.append(f"The original says “{word}”, and nothing in the check is negative")
    has = signs(texts)
    found += [
        f"The original says “{words}”, and the check runs the other way"
        for sign, words in directions(told).items()
        if has & set(OPPOSITE) and sign not in has
    ]
    return found


def plain(number: str) -> str:
    return f"{float(number):g}"

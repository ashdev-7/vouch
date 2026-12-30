"""Plain words for people who are new here: which group a rule is in, its parts, and how far a check has come."""

from core.confidence import SUPPORTED
from core.harness import Harness
from core.judge import parse_rule
from core.language import CannotTest
from core.render import Words, tested_for_empty

GROUPS = {  # key: (name, colour, what it means for the reader)
    "strong": (
        "Passed",
        "good",
        "The old program agreed in every test, and we know of nothing important that was left out. Start here.",
    ),
    "gaps": (
        "Passed, with gaps",
        "warn",
        "The old program agreed in every test, but some situations were not tried. Read them before you decide.",
    ),
    "wrong": (
        "Wrong",
        "bad",
        "The old program does something else. These can't be approved, so there is nothing for you to do.",
    ),
    "untested": (
        "Couldn't be tested",
        "none",
        "Only the AI's own words, with no evidence. These can't be approved, so there is nothing for you to do.",
    ),
    "decided": ("Decided", "info", "Somebody has already approved or rejected these."),
}
TO_DECIDE = ("strong", "gaps")
BY_STATUS = {"weak": "gaps", "broken": "wrong", "unstable": "wrong"}
BY_STATUS |= {"approved": "decided", "rejected": "decided", "stale": "decided"}


def group_of(rule: dict) -> str:
    if rule["status"] == "held":
        return "strong" if rule["verdict"] == SUPPORTED else "gaps"
    return BY_STATUS.get(rule["status"], "untested")


def in_groups(rules: list[dict]) -> dict[str, list[dict]]:
    found = {key: [] for key in GROUPS}
    for rule in rules:
        found[group_of(rule)].append(rule)
    return found


def parts_of(rule: dict, harness: Harness) -> dict | None:
    """The checked sentence in pieces: every condition, then the result. None if it does not come apart safely."""
    try:
        parsed = parse_rule(
            {"when": rule["when_expr"], "target": rule["target"], "expect": rule["expect_expr"]}, harness
        )
    except CannotTest:
        return None
    if parsed.when.data == "true":
        when, start = [], "Always, "
    else:
        words = Words(harness, tested_for_empty(parsed.when) | tested_for_empty(parsed.expect))
        joined = parsed.when.data == "and_"
        when = [words.text(node) for node in (parsed.when.children if joined else [parsed.when])]
        start = f"When {words.text(parsed.when)}, "
    if not rule["sentence"].startswith(start):  # written by an older version, so show the sentence as it was approved
        return None
    then = rule["sentence"].removeprefix(start)
    if (
        rule["expect_expr"].isidentifier() and rule["expect_expr"] in harness.variables
    ):  # not "the rounded amount is amount"
        then = then.replace(" is ", " is the same as the ", 1)
    return {"when": when, "then": then[0].upper() + then[1:]}


def steps_of(run: dict, groups: dict[str, list], caught: int) -> list[dict]:
    """The four steps of every check. state: done, now or next."""
    count = {key: len(rules) for key, rules in groups.items()}
    total, left = sum(count.values()), sum(count[key] for key in TO_DECIDE)
    approved = sum(rule["status"] == "approved" for rule in groups["decided"])
    active, ended = run["status"] in ("queued", "running"), run["status"] in ("cancelled", "failed")
    tested = f"{caught} wrong at first, {count['untested']} couldn't be tested"
    if ended:
        decide = "Stopped, so nothing to decide"
    elif active:
        decide = "Starts when the tests are done"
    else:
        decide = f"{approved} approved, {left} left" if approved else f"{left} waiting for you"
    here = 2 if active else 4 if not left and approved else 3
    here = 5 if run["pr_url"] else 0 if ended else here
    texts = [
        ("AI explains the code", f"{total} rule{'' if total == 1 else 's'} written"),
        ("Vouch tests each rule", "Testing now" if active else tested),
        ("You decide", decide),
        ("Publish to GitHub", "Pull request open" if run["pr_url"] else "Shares what you approved"),
    ]
    return [
        {"name": name, "text": text, "state": "done" if n < here else "now" if n == here else "next"}
        for n, (name, text) in enumerate(texts, 1)
    ]

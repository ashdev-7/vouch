"""The game on the first page may only show what the saved run says."""

import gzip
import json

import pytest

from app.web.home import BETS
from app.web.trace import trace
from scripts.make_bets import RUN, recorded, totals

SAVED = json.loads(gzip.decompress(RUN.read_bytes()))


@pytest.mark.parametrize("bet", BETS["rounds"], ids=lambda bet: bet["rule"][:8])
def test_every_test_in_the_game_is_a_recorded_one(bet):
    facts = recorded(SAVED, bet["rule"])
    assert {key: bet[key] for key in facts} == facts
    assert bet["holds"] == ("x" not in bet["beats"]) and len(bet["beats"]) == len(bet["tests"])
    assert all((said == did) == (beat == ".") for beat, (_, said, did) in zip(bet["beats"], bet["tests"], strict=True))
    assert len(bet["lines"]) <= 5  # the most that we quote for one rule (PRD)


def test_the_totals_come_from_the_same_run():
    assert {key: BETS[key] for key in ("tested", "wrong")} == totals(SAVED)


def test_the_line_swings_only_where_a_test_did_not_agree():
    assert trace("....")["spike"] == "" and trace("....")["calm"].count("M") == 4
    broken = trace("..x")
    assert broken["spike"].startswith("M666.7") and broken["spike"].count("M") == 1
    assert trace("") == {"calm": "", "spike": ""}

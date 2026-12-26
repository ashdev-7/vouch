"""Everything that the code reads is either changed by our tests or named as not tested."""

import pytest

from core.blind import blind_spots, found, problems, unexplained
from core.harness import Limit, harnesses
from core.language import parse
from core.sources import CACHE

pytestmark = pytest.mark.skipif(not CACHE.exists(), reason="the ADempiere files are not here")


def test_nothing_is_left_unexplained():
    assert problems() == {}


def test_a_forgotten_payment_schedule_is_found_and_shown():
    """Two reviewers found this gap by hand on 26 December. The harness then had no payment schedule at all."""
    harness = harnesses()["invoiceDiscount"]
    kept = {n: v for n, v in harness.variables.items() if not n.startswith("schedule")}
    args = harness.call.args | {"P_C_INVOICEPAYSCHEDULE_ID": 0}
    old = harness.model_copy(
        update={"variables": kept, "call": harness.call.model_copy(update={"args": args}), "not_tested": []}
    )
    spots = found(old)
    assert {"C_INVOICE.ISPAYSCHEDULEVALID", "C_INVOICEPAYSCHEDULE.DISCOUNTAMT"} <= set(spots)
    assert "argument P_C_INVOICEPAYSCHEDULE_ID" in spots
    assert "Never changed in our tests: C_INVOICE.ISPAYSCHEDULEVALID" in blind_spots(old, [])
    assert unexplained(harness) == []


def test_a_limit_is_left_out_for_rules_it_cannot_touch():
    harness = harnesses()["paymentTermDiscount"]
    off, on = {"next_business_day": "N", "pay_date": 1}, {"next_business_day": "Y", "pay_date": 1}
    assert blind_spots(harness, [off]) == blind_spots(harness, [on | {"pay_date": None}]) == []
    assert len(blind_spots(harness, [off, on])) == 1


@pytest.mark.parametrize("name", list(harnesses()) if CACHE.exists() else [])
def test_limits_are_well_written(name):
    harness = harnesses()[name]
    for limit in harness.not_tested:
        assert isinstance(limit, Limit) and not limit.about.endswith(".")
        parse(limit.matters_if, set(harness.variables))
        assert limit.effect == "unknown" or limit.matters_if == "true"

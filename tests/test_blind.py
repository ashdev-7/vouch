"""Everything that the code reads is either changed by our tests or named as not tested."""

from datetime import date

import pytest

from core.blind import blind_spots, found, problems, scope_of, unexplained
from core.harness import Limit, base_case, harnesses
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
    base = base_case(harness, date(2026, 12, 27))
    off, on = base | {"next_business_day": "N"}, base | {"next_business_day": "Y"}
    assert blind_spots(harness, [off]) == blind_spots(harness, [on | {"pay_date": None}]) == []
    assert len(blind_spots(harness, [off, on])) == 1


@pytest.mark.parametrize("name", list(harnesses()) if CACHE.exists() else [])
def test_limits_are_well_written(name):
    harness = harnesses()[name]
    for limit in harness.not_tested:
        assert isinstance(limit, Limit) and not limit.about.endswith(".")
        parse(limit.matters_if, set(harness.variables))
        assert limit.effect == "unknown" or limit.matters_if == "true"


def test_scope_limits_reach_the_rule():
    """The audit's S7: "paid = the two allocations" passed every test, and nobody was told that there were only two."""
    harness = harnesses()["invoicePaid"]
    assert any("exactly two allocations" in text for text in scope_of(harness))
    assert any("more than two" in text for text in blind_spots(harness, [base_case(harness, date(2026, 12, 27))]))


@pytest.mark.parametrize("name", ["invoicePaid", "paymentAllocated", "invoiceOpen", "paymentAvailable"])
def test_a_unit_that_adds_up_rows_says_how_many_were_tried(name):
    harness = harnesses()[name]
    env = base_case(harness, date(2026, 12, 27))
    assert any("allocation" in text and "Another number of" in text for text in blind_spots(harness, [env]))

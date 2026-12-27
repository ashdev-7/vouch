"""The map of the code, and testing approved rules again. The AI is a fake that has no answers left."""

import pytest
from fastapi.testclient import TestClient

from core import evidence_key
from core.harness import everything_called, harnesses, units
from core.impact import affected, drawing, parts
from core.sources import CACHE
from jobs.retest import follow, rules_in_force
from jobs.units import sync_units
from scripts.migrate import migrate
from tests.conftest import SAVED
from tests.fake_site import Site
from tests.test_app import decide, rules, start

pytestmark = pytest.mark.skipif(not CACHE.exists(), reason="run scripts/fetch_adempiere.py first")
TITLE = "Discount on the lines total"


@pytest.mark.parametrize("unit", units())
def test_the_map_agrees_with_the_catalogue(unit):
    """Two separate sources: the map is read from the code, the catalogue is written by hand."""
    of_file = {file: key for key, part in parts().items() for file in part.files}
    reached = {key for key in parts() if unit.upper() in affected(key)}
    tables = {key for key in reached if parts()[key].kind == "table"}
    assert reached - tables == {of_file[path] for path in everything_called(unit)}
    assert tables == {table.upper() for table in harnesses()[unit].tables}


def test_a_change_is_followed_through_a_view():
    assert affected("PAYMENTTERMDUEDATE") == {
        "PAYMENTTERMDUEDATE": 0, "C_INVOICE_V": 1, "INVOICEOPEN": 2, "INVOICEOPENTODATE": 2,
    }  # fmt: skip


def test_a_column_with_the_name_of_a_function_is_not_a_call():
    assert "DOCUMENTNO" not in parts()["C_INVOICE_V"].uses


def test_every_drawing_points_forward():
    for key in parts():
        picture = drawing(key)
        assert len(picture["boxes"]) == len(affected(key))
        assert all(x1 < x2 for x1, _, x2, _ in picture["lines"])


def test_quoted_lines_are_found_again_after_a_change():
    cite = {"start": 2, "end": 2, "quote": "b := 1;"}
    assert follow([cite], "a\n  b  := 1;\n") == [cite]
    assert follow([cite], "new\na\nb := 1;\n") == [cite | {"start": 3, "end": 3}]
    assert follow([cite], "a\nb := 2;\n") == []
    assert follow([cite], "b := 1;\na\nb := 1;\n") == []  # nobody knows which one


@pytest.fixture
def approved(empty_database, trial):
    """A site with one approved rule."""
    migrate(empty_database)
    site = Site(empty_database, trial, SAVED["extract"], SAVED["repair"])
    with TestClient(site.app):
        start(site, site.browser("engineer"))
        assert site.worker.step()
        assert decide(site.browser("approver"), rules(site)[TITLE], checked="yes").status_code == 303
        yield site


def retest(site, part="nextBusinessDay", key="r" * 20):
    reply = site.browser("engineer").post("/impact", part=part, key=key)
    assert reply.status_code == 303, reply.text
    assert site.worker.step()
    return reply.headers["location"]


def copy_of(site):
    return site.db.one("SELECT * FROM rule WHERE retest_of IS NOT NULL ORDER BY created_at DESC LIMIT 1")


def test_an_out_of_date_rule_is_tested_and_approved_again_without_ai(approved):
    site, old = approved, rules(approved)[TITLE]
    site.db.run("UPDATE code_unit SET content_hash = 'older' WHERE id = %s", [old["unit_id"]])
    site.app.state.unit_ids = site.worker.unit_ids = sync_units(site.db)
    site.db.run("INSERT INTO preflight (unit_id) SELECT id FROM code_unit ON CONFLICT DO NOTHING")
    page = site.browser("engineer").get("/impact?part=nextBusinessDay").text
    assert "1 of them is out of date" in page and "invoiceDiscount · 1" in page
    assert "1 approved rule is out of date" in site.browser("engineer").get("/impact").text

    calls, site.app.state.has_ai = len(site.ai.calls), False  # as on the public site before it has a key
    address, new = retest(site), copy_of(site)
    assert (new["status"], new["origin"], len(site.ai.calls)) == ("held", old["origin"], calls)
    assert new["unit_id"] != old["unit_id"] and new["cites"] == old["cites"]
    text = site.browser("engineer").get(address).text
    assert "No AI was used" in text and "Behaviour that no rule explains" not in text
    review = site.browser("approver").get(f"{address}/review").text
    assert "Approved before by approver" in review

    assert [r["id"] for r in rules_in_force(site.db)] == [old["id"]]  # a passed test is not an approval
    assert decide(site.browser("approver"), new, checked="yes").status_code == 303
    assert [(r["id"], r["status"]) for r in rules_in_force(site.db)] == [(new["id"], "approved")]
    assert site.browser("engineer").post(f"{address}/publish").status_code == 303
    assert "did not look for behaviour" in site.hub.pulls[0]["body"]


def test_a_rule_that_breaks_in_a_retest_loses_its_approval(approved):
    site, old = approved, rules(approved)[TITLE]
    site.db.run("UPDATE rule SET expect_expr = '0' WHERE id = %s", [old["id"]])  # as if it had slipped through
    calls = len(site.ai.calls)
    retest(site, "invoiceDiscount")
    assert copy_of(site)["status"] == "broken" and len(site.ai.calls) == calls  # and it was not "corrected"
    assert site.db.one("SELECT status FROM rule WHERE id = %s", [old["id"]])["status"] == "stale"
    assert site.db.one("SELECT 1 AS yes FROM audit_event WHERE action = 'approved rule broke'")
    first_run = f"/runs/{old['run_id']}/publish"
    assert site.browser("engineer").post(first_run).status_code == 409  # so it cannot be published any more


def test_a_retest_uses_new_inputs(approved):
    before = approved.db.one("SELECT count(*) AS n FROM attempt")["n"]
    retest(approved)
    assert approved.db.one("SELECT count(*) AS n FROM attempt")["n"] > before


def test_the_page_refuses_unknown_names_and_code_without_rules(approved):
    browser = approved.browser("engineer")
    assert browser.get("/impact?part=nothing").status_code == 404
    assert browser.post("/impact", part="nothing", key="k" * 20).status_code == 404
    assert browser.post("/impact", part="acctBalance", key="k" * 20).status_code == 409
    assert "No approved rule depends on this yet" in browser.get("/impact?part=acctBalance").text
    assert approved.browser().get("/impact").headers["location"] == "/login"


def test_a_changed_harness_makes_approved_rules_stale(approved, monkeypatch):
    """The audit's ORA-5: an approval rests on its evidence, and other tests are other evidence."""
    site, old = approved, rules(approved)[TITLE]
    publish = f"/runs/{old['run_id']}/publish"
    changed = harnesses()["invoiceDiscount"].model_copy(update={"notes": "One more holiday"})
    monkeypatch.setitem(harnesses(), "invoiceDiscount", changed)
    refused = site.browser("engineer").post(publish)  # even before the next start of the app notices
    assert refused.status_code == 409 and "test" in refused.text.lower() and not site.hub.pulls
    sync_units(site.db)
    assert site.db.one("SELECT status FROM rule WHERE id = %s", [old["id"]])["status"] == "stale"
    assert site.browser("engineer").post(publish).status_code == 409


def test_a_changed_engine_makes_approved_rules_stale(approved, monkeypatch):
    monkeypatch.setattr("core.evidence_key.engine_version", lambda: "another engine")
    sync_units(approved.db)
    assert rules(approved)[TITLE]["status"] == "stale"


def test_the_same_evidence_keeps_the_approval(approved):
    sync_units(approved.db)
    assert rules(approved)[TITLE]["status"] == "approved"


def test_a_changed_postgres_function_makes_approved_rules_stale(approved, monkeypatch):
    """The second audit, ORA-7: the key held the Oracle code, although PostgreSQL's version was tested."""
    site, real = approved, evidence_key.port_files
    old = rules(site)[TITLE]
    assert old["status"] == "approved" and evidence_key.is_current(old | {"unit": "invoiceDiscount"})
    monkeypatch.setattr(evidence_key, "port_files", lambda: [*real(), "p.NetDays + 7"])
    evidence_key.code_version.cache_clear()
    try:
        assert not evidence_key.is_current(old | {"unit": "invoiceDiscount"})
        sync_units(site.db)
        assert rules(site)[TITLE]["status"] == "stale"
    finally:
        evidence_key.code_version.cache_clear()


def test_the_key_covers_the_files_that_run_on_each_database():
    text = "".join(evidence_key.port_files())
    assert "ADD_MONTHS" in text and "class PostgresSandbox" in text and "p.NetDays" in text
    assert evidence_key.code_version("invoiceDiscount", "oracle") != evidence_key.code_version(
        "invoiceDiscount", "postgres"
    )

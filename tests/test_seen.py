"""What a rule may know about a record: only what the program could read. Both mistakes were found on 29 December, when
every score of the labelled rules was checked by hand."""

from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

import pytest

from core.blind import scope_of
from core.domain import missing_rows
from core.evidence_key import port_files
from core.harness import base_case, fits_column, harnesses, place
from core.judge import Outcome, agrees, attack, parse_rule
from core.language import evaluate
from core.seen import links, picks, seen
from core.sources import CACHE
from core.unreached import parts

TODAY = date(2026, 3, 1)


def currency_round(env, _fresh=False):
    """What the old function does. It finds no precision for a currency that does not exist."""
    amount, found = env["amount"], env["currency_id"] == 9101
    standard, costing = (env["std_precision"], env["cost_precision"]) if found else (None, None)
    if amount is None or standard is None:
        return Outcome("ok", {"result": amount})
    places = costing if env["costing"] == "Y" else standard
    rounded = None if places is None else amount.quantize(Decimal(1).scaleb(-int(places)), ROUND_HALF_UP)
    return Outcome("ok", {"result": rounded})


def test_a_missing_currency_has_no_precision():
    """R005, a true rule, was called wrong: the program had no precision, and the rule was told that it is 2."""
    harness = harnesses()["currencyRound"]
    when = "amount is not null and std_precision is not null and (costing is null or costing != 'Y')"
    rule = parse_rule({"when": when, "target": "result", "expect": "round(amount, std_precision)"}, harness)
    assert attack(rule, harness, "", TODAY, currency_round).status == "held"


def test_a_wrong_rule_about_the_same_currency_is_still_broken():
    harness = harnesses()["currencyRound"]
    rule = parse_rule({"when": "std_precision is not null", "target": "result", "expect": "amount"}, harness)
    assert attack(rule, harness, "", TODAY, currency_round).status == "broken"


def test_the_column_follows_the_record_that_is_asked_for():
    harness = harnesses()["currencyRate"]
    base = base_case(harness, TODAY) | {"from_emu": "Y", "to_emu": "N"}
    assert seen(harness, base)["from_emu"] == "Y"
    assert seen(harness, base | {"from_currency": Decimal(91002)})["from_emu"] == "N"  # now the other currency
    assert seen(harness, base | {"from_currency": Decimal(91003)})["from_emu"] == "N"  # from the rows of the file
    assert seen(harness, base | {"from_currency": Decimal(999999)})["from_emu"] is None
    assert seen(harness, base | {"from_currency": None})["from_emu"] is None


def test_a_number_with_empty_decimals_is_the_same_record():
    """The first full run with real AI, 30 December: currency 91002.000000 was not taken for currency 91002."""
    harness = harnesses()["currencyRate"]
    env = base_case(harness, TODAY) | {"to_emu": "Y", "from_currency": Decimal("91002.000000")}
    assert seen(harness, env)["from_emu"] == "Y"


@pytest.mark.parametrize("unit", ["currencyRate", "currencyConvert"])
def test_a_stored_rate_belongs_to_two_currencies(unit):
    """The same run: seven rules were tried with a pair that has no rate, and were told that the rate is 1.25."""
    harness = harnesses()[unit]
    base = base_case(harness, TODAY)
    assert seen(harness, base)["rate"] == base["rate"]
    turned = {"from_currency": base["to_currency"], "to_currency": base["from_currency"]}
    for change in ({"from_currency": Decimal(999999)}, {"to_currency": None}, turned):
        assert seen(harness, base | change)["rate"] is None


def test_each_link_names_an_argument_and_the_record_it_picks_normally():
    linked = 0
    for harness in harnesses().values():
        for name, variable in harness.variables.items():
            if variable.of:
                linked += 1
                assert all(harness.variables[pick].arg for pick in picks(variable)), f"{harness.unit}: {name}"
                table, _, key_name, key = place(variable.set)
                row = next(row for row in harness.rows[table] if row[key_name] == key)
                for column, pick in links(variable).items():
                    assert row[column] == harness.variables[pick].base, f"{harness.unit}: {name}"
    assert linked


@pytest.mark.parametrize("number", ["20100", "-20100"])
def test_an_error_number_counts_with_and_without_its_minus(number):
    """The code says -20100, and Oracle's driver says 20100. Both name the same error (R043)."""
    outcome = Outcome("app_error", error=20100)
    assert agrees(Decimal(number), outcome, "error", harnesses()["AD_Sequence_Doc"])
    assert not agrees(Decimal(number) - 1, outcome, "error", harnesses()["AD_Sequence_Doc"])


@pytest.mark.parametrize(
    ("unit", "name", "tried"), [("paymentTermDiscount", "term_id", 9300), ("nextBusinessDay", "client_id", 9201)]
)
def test_the_number_of_another_record_does_not_count_as_a_row(unit, name, tried):
    """R127 and R176: the tables hold a client 9300 and a holiday 9201, but no such payment term and no such client."""
    harness = harnesses()[unit]
    env = base_case(harness, TODAY)
    assert missing_rows(harness, [env]) == []
    assert "only a missing row was tried" in " ".join(missing_rows(harness, [env | {name: Decimal(tried)}]))


@pytest.mark.parametrize(
    ("when", "expect", "named"),
    [
        ("doc_date is null or term_id == 1", "0", True),
        ("term_id in (9901, 1)", "0", True),
        ("doc_date is null", "if(term_id == 1, 0, 0)", True),
        ("doc_date is null", "if(term_id == 9901, 0, 0)", True),  # the other half has only terms that do not exist
        ("doc_date is null or term_id == 0", "0", False),
        ("doc_date is null or term_id == 9901", "0", False),
        ("doc_date is null", "0", False),
    ],
)
def test_a_missing_row_does_not_hide_behind_another_part_of_the_rule(when, expect, named):
    """Found on Oracle on 31 December: "no document date, or term 1: 0 days" was called supported. Our tables have no
    term 1, and the empty dates came with term 9901, so it looked as if a real term had been tried."""
    harness = harnesses()["paymentTermDueDays"]
    rule = parse_rule({"when": when, "target": "result", "expect": expect}, harness)
    base = base_case(harness, TODAY)
    tried = [
        base | {"doc_date": day, "term_id": Decimal(term)} for day in (base["doc_date"], None) for term in (9901, 1, 0)
    ]
    matching = [env for env in tried if evaluate(rule.when, env) is True]
    found = [text for part in parts(rule.when, rule.expect, matching) for text in missing_rows(harness, part)]
    assert bool(found) is named, found


@pytest.mark.parametrize(
    "unit", ["paymentTermDiscount", "paymentTermDueDate", "paymentTermDueDays", "nextBusinessDay"]
)
def test_the_reader_is_told_that_dates_have_no_time(unit):
    """R022: "the due date is the document date" is wrong at 14:30, because the code cuts the time off."""
    assert any("time of day" in text for text in scope_of(harnesses()[unit]))


@pytest.mark.skipif(not CACHE.exists(), reason="run scripts/fetch_adempiere.py first")
def test_the_fingerprint_is_the_same_on_windows_and_linux():
    """A run recorded on Windows was outdated on the live site, because Windows sorts names without case."""
    names = [path.as_posix() for path in (CACHE / "postgresql").rglob("*.sql")]
    expected = [Path(name).read_text(encoding="utf-8", errors="replace") for name in sorted(names)]
    assert port_files()[: len(names)] == expected


def test_a_stored_currency_is_always_one_that_exists():
    """The full run with real AI, 30 December: a rule was rejected for an invoice in currency -1."""
    checked = 0
    for harness in harnesses().values():
        for name, variable in harness.variables.items():
            column = place(variable.set)[1].name if variable.set else ""
            known = {row[column] for row in harness.rows.get(column.removesuffix("_ID"), []) if column.endswith("_ID")}
            if known:
                checked += 1
                tried = [Decimal(n) for n in range(-5, 100_000)]
                assert {v for v in tried if fits_column(variable, v)} == known, f"{harness.unit}: {name}"
    assert checked == 7

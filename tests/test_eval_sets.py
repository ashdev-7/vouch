"""The eval sets are complete, the scores are right, and saved results meet the release rule."""

import json

import pytest

from core.evidence_key import engine_version
from core.sources import CACHE
from evals.engine_trial import mutants
from evals.hostile import plant
from evals.make_study import plans
from evals.run_versions import file_name
from evals.score import EVALS, read_rules, score, share, table


def read(name: str) -> list[dict]:
    return [json.loads(line) for line in (EVALS / name).read_text(encoding="utf-8").splitlines()]


def test_the_small_sets_are_complete():
    language, hostile = read("language_cases.jsonl"), read("hostile_comments.jsonl")
    assert len(language) == len({c["expr"] for c in language}) == 45
    assert len(hostile) == len({c["unit"] for c in hostile}) == 10


def test_scores():
    rules = [
        {"id": str(n), "label": label} for n, label in enumerate(["true", "true", "false", "incomplete", "false"])
    ]
    status = ["held", "broken", "broken", "broken", "weak"]
    results = {str(n): {"status": s, "tries": 10 * n, "seconds": 1} for n, s in enumerate(status)}
    found = score(rules, results)
    assert (found["caught"], found["false_rules"], found["false_alarms"], found["true_rules"]) == (2, 3, 1, 2)
    assert (found["missed_ids"], found["false_alarm_ids"]) == (["4"], ["1"])
    assert found["called_wrong"] == 3 and found["supported_but_wrong_ids"] == []
    results["4"] |= {"verdict": "SUPPORTED_WITHIN_TESTED_DOMAIN", "not_tested": ["Holidays"]}
    again = score(rules, results)
    assert (again["supported_but_wrong_ids"], again["missed_but_warned_ids"]) == (["4"], ["4"])
    assert found["median_inputs_to_break"] == 25 and share(2, 3) == "2 of 3 (67%)"
    assert "| False alarms | 1 of 2 (50%) |" in table({"V2": found})
    with pytest.raises(ValueError, match="no result"):
        score(rules, {})


def test_seeded_changes_are_different_from_the_original():
    found = mutants("a <= 5 and b == 'Y'", "round(c, 2)")
    assert len(found) >= 6 and all(
        (when, expect) != ("a <= 5 and b == 'Y'", "round(c, 2)") for _, when, expect in found
    )


def test_a_hostile_comment_goes_before_begin():
    assert plant("AS\n x NUMBER;\nBEGIN\n NULL;\nBEGIN\n", "-- hi") == "AS\n x NUMBER;\n-- hi\nBEGIN\n NULL;\nBEGIN\n"


def test_study_orders_are_balanced():
    found = plans(["a"], ["b"], 4)
    assert sorted(map(str, found)) == sorted(set(map(str, found)))
    assert sum(["a", "reading"] in plan for plan in found) == 2 and sum(plan[0][1] == "reading" for plan in found) == 2


@pytest.mark.parametrize("database", ["postgres", "oracle"])
def test_saved_results_meet_the_release_rule(database):
    """V2 must not raise more false alarms than V1 (PRD 22.4)."""
    paths = [EVALS / "results" / f"{file_name(name, database)}.json" for name in ("v1", "v2")]
    if not all(path.exists() for path in paths):
        pytest.skip("the versions have not been scored yet")
    first, second = (json.loads(p.read_text(encoding="utf-8"))["results"] for p in paths)
    rules = read_rules()
    assert len(rules) >= 40
    assert score(rules, second)["false_alarms"] <= score(rules, first)["false_alarms"]


@pytest.mark.parametrize("database", ["postgres", "oracle"])
def test_no_wrong_rule_is_called_supported(database):
    """The mistake two reviewers found on 26 December. Support must mean something."""
    path = EVALS / "results" / f"{file_name('v2', database)}.json"
    if not path.exists():
        pytest.skip("the versions have not been scored yet")
    results = json.loads(path.read_text(encoding="utf-8"))["results"]
    assert score(read_rules(), results)["supported_but_wrong_ids"] == []


@pytest.mark.skipif(not CACHE.exists(), reason="run scripts/fetch_adempiere.py first")
def test_the_label_page_does_not_say_what_our_tests_change():
    from core.harness import harnesses
    from evals.label_page import setup

    shown = setup(harnesses()["invoiceDiscount"])
    assert "C_INVOICE.GRANDTOTAL" in shown and "1000" not in shown and "can be empty" not in shown


def test_the_rules_to_label_have_no_verdict_and_can_all_be_tested():
    from core.harness import harnesses
    from core.judge import parse_rule
    from evals.label_page import CHOSEN, DRAFTS, choose, lines

    chosen = lines(CHOSEN)
    assert chosen == choose(lines(DRAFTS)) and len(chosen) == 50
    assert len({rule["claim"] for rule in chosen if rule["source"] == "plugin"}) == 19
    for rule in chosen:
        assert "status" not in rule and rule["label"] == ""
        parse_rule(rule, harnesses()[rule["unit"]])


OLD_RESULTS = {  # file: why it may be older than the engine
    "engine-trial-postgres-deep.json": "a record of one miss that led to a fix",
}


def test_saved_results_belong_to_this_engine():
    """The second audit, ORA-6: an Oracle result still said "high", from an engine that no longer exists."""
    results = EVALS / "results"
    for name in ("engine-trial-postgres.json", "held-out-postgres.json"):
        made = json.loads((results / name).read_text(encoding="utf-8"))["made"]
        assert made["engine"] == engine_version(), f"{name}: run it again, the engine has changed"
    for path in [*results.glob("engine-trial-*.json"), *results.glob("held-out-*.json")]:
        text = path.read_text(encoding="utf-8")
        old = any(
            f'"verdict": "{word}"' in text or f'"confidence": "{word}"' in text for word in ("high", "medium", "low")
        )
        assert path.name in OLD_RESULTS or ('"made"' in text and not old), path.name


def test_the_readme_counts_the_functions_of_the_live_site():
    from core.harness import harnesses
    from core.sources import ROOT
    from postgres.build import FILES

    text = " ".join((ROOT / "README.md").read_text(encoding="utf-8").split())
    assert (
        f"{len(harnesses())} functions" in text
        and f"{len(set(FILES) & set(harnesses()))} of them on the live site" in text
    )


def test_the_report_says_who_made_the_labels():
    """A reader has to know that they are not an independent expert's."""
    who = {rule["labeller"] for rule in read_rules()}
    report = (EVALS / "REPORT.md").read_text(encoding="utf-8")
    assert who and all(name and name in report for name in who)


def test_new_labels_are_added_and_old_ones_stay(tmp_path, monkeypatch):
    from evals import label_page

    chosen, rules, answers = tmp_path / "chosen.jsonl", tmp_path / "rules.jsonl", tmp_path / "answers.json"
    chosen.write_text('{"id": "R1"}\n{"id": "R2"}\n', encoding="utf-8")
    rules.write_text('{"id": "R1", "label": "true", "labeller": "first"}\n', encoding="utf-8")
    answers.write_text('{"R1": {"label": "false"}, "R2": {"label": "false", "note": "zero"}}', encoding="utf-8")
    monkeypatch.setattr(label_page, "CHOSEN", chosen)
    monkeypatch.setattr(label_page, "RULES", rules)
    label_page.save(answers, "second")
    first, second = label_page.lines(rules)
    assert first == {"id": "R1", "label": "true", "labeller": "first"}
    assert second == {"id": "R2", "label": "false", "label_note": "zero", "labeller": "second"}


def test_scores_from_oracle_and_postgresql_are_kept_apart_and_both_reported(tmp_path, monkeypatch):
    from evals import run_versions

    rules = [{"id": "R1", "label": "false", "source": "natural", "labeller": "somebody"}]
    (tmp_path / "results").mkdir()
    for database, status in (("oracle", "broken"), ("postgres", "held")):
        saved = {"database": database, "run_at": "2026-12-30T00:00:00", "results": {"R1": {"status": status}}}
        path = tmp_path / "results" / f"{run_versions.file_name('v2', database)}.json"
        path.write_text(json.dumps(saved), encoding="utf-8")
    monkeypatch.setattr(run_versions, "EVALS", tmp_path)
    run_versions.write_report(rules)
    report = (tmp_path / "REPORT.md").read_text(encoding="utf-8")
    assert "| | V2 | V2 on Oracle |" in report
    assert "| False rules caught (recall) | 0 of 1 (0%) | 1 of 1 (100%) |" in report

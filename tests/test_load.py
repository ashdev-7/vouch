"""What keeps the site quick when many people use it. The load test itself is in load/."""

import csv
import re
from pathlib import Path

import pytest

from app import main
from load import seed
from load.report import report
from tests.test_app import finished, site  # noqa: F401 (pytest fixtures)
from tests.test_hostile import pages  # noqa: F401 (a pytest fixture)


def test_browsers_keep_our_files_until_they_change(pages):  # noqa: F811
    browser = pages.browser()
    files = re.findall(r'(?:href|src)="(/static/[^"]+)"', browser.get("/").text)
    assert len(files) >= 5
    for file in files:
        answer = browser.get(file)
        assert answer.status_code == 200 and "immutable" in answer.headers["cache-control"], file


def test_the_first_page_is_built_once_and_holds_nothing_personal(pages):  # noqa: F811
    one, two = pages.browser().get("/"), pages.browser().get("/")
    assert one.text == two.text and "landing.html" in pages.app.state.built
    assert "csrf" not in one.text
    pages.browser("engineer").get("/guide")
    assert "engineer" not in pages.browser().get("/guide").text


def test_home_does_not_read_a_finished_check_again(finished, monkeypatch):  # noqa: F811
    site, _ = finished  # noqa: F811
    browser, asked = site.browser("approver"), []
    first = browser.get("/").text
    read = type(site.app.state.db).all
    monkeypatch.setattr(
        type(site.app.state.db), "all", lambda db, sql, *more: asked.append(sql) or read(db, sql, *more)
    )
    again = browser.get("/").text
    without_key = re.compile(r'value="[0-9a-f]{32}"')
    assert without_key.sub("", again) == without_key.sub("", first)
    assert not [sql for sql in asked if "rule_attempt" in sql]


def test_when_too_busy_it_says_so_at_once_and_recovers(pages, monkeypatch):  # noqa: F811
    monkeypatch.setattr(main, "MAX_AT_ONCE", 0)
    busy = pages.browser().http.get("/")
    assert busy.status_code == 503 and busy.headers["retry-after"] == "5"
    assert pages.browser().http.get("/healthz").status_code == 200  # or the host would restart us
    monkeypatch.undo()
    assert pages.browser().get("/").status_code == 200 and pages.app.state.at_once == 0


def test_the_load_report_counts_failures_and_slow_pages():
    def line(n, label="Home", success="true", code="200"):
        return {
            "timeStamp": str(1000 * n),
            "elapsed": str(n),
            "label": label,
            "success": success,
            "responseCode": code,
        }

    rows = [line(n) for n in range(1, 100)] + [line(100, "Guide", "false", "503")]
    found = report(rows, people=100, processes=1)
    assert (found["pages"], found["failed"], found["failed_with"]) == (100, 1, ["503"])
    assert (found["median_ms"], found["p95_ms"], found["slowest_ms"]) == (51, 96, 100)
    assert found["pages_per_second"] == 1.0 and found["by_page"]["Guide"]["failed"] == 1


def test_the_people_of_the_load_test_can_open_their_pages(finished, monkeypatch, tmp_path):  # noqa: F811
    """31 December: the files were empty, JMeter opened no page, and the job was still green."""
    site, _ = finished  # noqa: F811
    monkeypatch.setattr(seed, "HERE", tmp_path)
    seed.write_people(site.app.state.db, site.app.state.settings, 3)
    visitors, members = (list(csv.reader((tmp_path / f"{name}.csv").open())) for name in ("visitors", "members"))
    assert len({address for (address,) in visitors}) == len(members) == 3
    address, session, run, rule = members[0]
    page = site.browser().http.get(f"/runs/{run}/review?rule={rule}", headers={"cookie": session})
    assert page.status_code == 200


def test_the_load_test_stops_when_one_of_its_steps_fails():
    script, job = Path("load/run.sh").read_text(), Path(".github/workflows/load.yml").read_text()
    assert "set -e" in script and "continue-on-error" not in job
    for step in ("scripts/migrate.py", "scripts/record_run.py load", "-m load.seed", "-m load.report"):
        assert re.search(rf"^python {re.escape(step)}[^&|]*$", script, re.MULTILINE), step


def test_the_people_are_never_made_in_another_database(monkeypatch):
    monkeypatch.setenv("SECRET_KEY", "k" * 40)
    monkeypatch.setenv("DATABASE_URL", "postgresql://vouch@127.0.0.1:1/vouch")
    with pytest.raises(SystemExit, match="Only for a database called load"):
        seed.main(1)

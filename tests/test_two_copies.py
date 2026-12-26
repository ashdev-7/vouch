"""Two copies of Vouch at the same time, as in every redeploy. Neither may spoil the work of the other."""

import pytest
from fastapi.testclient import TestClient

from jobs import queue
from jobs.locks import UnitLocks
from scripts.migrate import migrate
from tests.conftest import SAVED
from tests.fake_site import Site
from tests.test_app import start


@pytest.fixture
def site(empty_database, trial):
    migrate(empty_database)
    made = Site(empty_database, trial, SAVED["extract"], SAVED["repair"])
    with TestClient(made.app):
        yield made


def test_a_worker_that_was_frozen_cannot_save_over_the_new_one(site):
    """It freezes while it waits for the AI. Another worker takes the job and finishes it. Then the first wakes up."""
    start(site, site.browser("engineer"))
    ask, calls = site.ai.messages.create, []
    site.ai.answers *= 2

    def freeze_once(**request):
        calls.append(1)
        if len(calls) == 1:
            site.db.run("UPDATE job SET heartbeat_at = now() - interval '2 minutes'")
            queue.recover(site.db)
            assert site.worker.step()
        return ask(**request)

    site.ai.messages.create = freeze_once
    site.worker.step()
    titles = [r["title"] for r in site.db.all("SELECT title FROM rule WHERE version = 1")]
    assert len(titles) == len(set(titles)), titles
    assert site.db.one("SELECT status FROM run")["status"] == "ready"


def test_the_frozen_worker_loses_every_right_to_save(site):
    start(site, site.browser("engineer"))
    old = queue.claim(site.db)
    site.db.run("UPDATE job SET heartbeat_at = now() - interval '2 minutes'")
    queue.recover(site.db)
    new = queue.claim(site.db)
    assert new["id"] == old["id"] and new["lease"] == old["lease"] + 1
    for save in (lambda: queue.next_step(site.db, old, "gaps"), lambda: queue.finish_job(site.db, old)):
        with pytest.raises(queue.LostJob):
            save()
    queue.give_back(site.db, old)
    site.db.run("UPDATE run SET status = 'cancelled'")
    held = [(job["id"], job["lease"]) for job in (old, new)]
    assert queue.heartbeat(site.db, held) == {held[1]}
    assert site.db.one("SELECT status, step FROM job") == {"status": "running", "step": "extract"}


def test_a_unit_is_tested_by_one_copy_at_a_time(site):
    """Two UnitLocks stand for two processes: nothing is shared between them except PostgreSQL."""

    class Waiting(Exception):
        pass

    def give_up():
        raise Waiting

    here, there = UnitLocks(site.db), UnitLocks(site.db)
    with here.hold("acctBalance"):
        with pytest.raises(Waiting), there.hold("acctBalance", give_up):
            pass
        with there.hold("currencyRound", give_up):
            pass
    with there.hold("acctBalance", give_up):
        pass

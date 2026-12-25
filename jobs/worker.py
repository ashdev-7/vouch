"""Background threads that work through the queue (PRD 14 and 20)."""

import logging
import threading
import time
from contextlib import contextmanager

from ai.client import AiClient, AiError
from app.db import Database, audit
from app.logs import context
from core.harness import harnesses
from core.judge import SandboxFault
from jobs import queue
from jobs.evidence import Evidence
from jobs.steps import UnitSteps
from jobs.units import check_units
from oracle.preflight import preflight
from oracle.sandbox import DayChanged, ResetMismatch

log = logging.getLogger("vouch.worker")
STEPS = ("extract", "attack", "repair", "gaps")
UNITS_AT_ONCE, HEARTBEAT_SECONDS, WAKE_SECONDS = 2, 10, 300


class Stopped(Exception):
    """The run was cancelled or the app is closing."""


class Worker:
    def __init__(self, db: Database, ai: AiClient, sandboxes, unit_ids: dict[str, int], pause: float = 1.0):
        self.db, self.ai, self.sandboxes, self.unit_ids, self.pause = db, ai, sandboxes, unit_ids, pause
        self.stopping, self.active, self.cancelled = threading.Event(), set(), set()
        self.asleep_since: float | None = None
        self.threads: list[threading.Thread] = []
        self.locks = {name: threading.Lock() for name in harnesses()}
        # A unit that commits changes its tables for everybody, so units that share them take turns.
        committing = [h for h in harnesses().values() if h.reset == "restore"]
        shared, one = {t for h in committing for t in h.tables}, threading.Lock()
        self.locks |= {n: one for n, h in harnesses().items() if shared & set(h.tables)}

    def start(self) -> None:
        jobs = [self._beat, *[self._loop] * UNITS_AT_ONCE]
        self.threads = [threading.Thread(target=job, daemon=True) for job in jobs]
        for thread in self.threads:
            thread.start()

    def stop(self) -> None:
        self.stopping.set()
        for thread in self.threads:
            thread.join(timeout=15)

    def check(self) -> None:
        """Preflight for every unit."""
        is_valid = self.sandboxes.is_valid

        def one(harness) -> str | None:
            with self.locks[harness.unit]:
                return preflight(harness, self.sandboxes.open, is_valid)

        check_units(self.db, self.unit_ids, one)

    def _beat(self) -> None:
        checked = False
        while not self.stopping.wait(0 if not checked else HEARTBEAT_SECONDS):
            try:
                self.cancelled |= queue.heartbeat(self.db, list(self.active))
                queue.recover(self.db)
                if not checked and (checked := self.sandboxes.is_awake()):
                    threading.Thread(target=self._guard, args=[self.check], daemon=True).start()
            except Exception:
                log.exception("heartbeat failed")
            if not checked:
                self.stopping.wait(HEARTBEAT_SECONDS)

    def _guard(self, work) -> None:
        try:
            work()
        except Exception:
            log.exception("background work failed")

    def _loop(self) -> None:
        while not self.stopping.is_set():
            try:
                if not self.step():
                    self.stopping.wait(self.pause)
            except Exception:
                log.exception("worker failed")
                self.stopping.wait(5)

    def step(self) -> bool:
        """Do one job from the queue. False if there was nothing to do."""
        if not self.db.one("SELECT 1 AS found FROM job WHERE status = 'queued' LIMIT 1"):
            return False
        if not self._awake():
            return False
        job = queue.claim(self.db)
        if job is None:
            return False
        self.active.add(job["id"])
        try:
            self._do(job)
        finally:
            self.active.discard(job["id"])
            self.cancelled.discard(job["id"])
        return True

    def _awake(self) -> bool:
        """Wait up to 5 minutes for a sleeping database. The run stays queued meanwhile."""
        if self.sandboxes.is_awake():
            self.asleep_since = None
            return True
        self.asleep_since = self.asleep_since or time.monotonic()
        if time.monotonic() - self.asleep_since > WAKE_SECONDS:
            message = "The test database did not wake up"
            sql = "UPDATE job SET status = 'failed', error = %s WHERE status = 'queued' RETURNING run_id"
            for row in self.db.all(sql, [message]):
                queue.finish_run(self.db, row["run_id"])
            self.asleep_since = None
        return False

    def _check_stop(self, job: dict) -> None:
        if self.stopping.is_set() or job["id"] in self.cancelled:
            raise Stopped

    def _do(self, job: dict) -> None:
        unit = self.db.one("SELECT * FROM code_unit WHERE id = %s", [job["unit_id"]])
        run = self.db.one("SELECT config FROM run WHERE id = %s", [job["run_id"]])
        job["run_seed"] = run["config"].get("seed", 1)
        context.set({"run_id": job["run_id"], "unit": unit["name"]})
        start, error = time.perf_counter(), None
        try:
            with self._evidence(job, unit) as open_evidence:
                harness = harnesses()[unit["name"]]
                self._steps(job, UnitSteps(self.db, self.ai, job, unit, harness, open_evidence))
        except Stopped:
            if job["id"] not in self.cancelled:
                return queue.give_back(self.db, job["id"])
            error = "Cancelled"
        except DayChanged:
            return queue.give_back(self.db, job["id"])  # the same step runs again with the new date
        except AiError as problem:
            error = str(problem)
        except ResetMismatch as problem:
            error = "Stopped: the test data could not be restored"
            audit(self.db, "vouch", "reset mismatch", job["run_id"], unit=unit["name"])
            log.error("reset mismatch: %s", problem)
        except SandboxFault as problem:
            error = "Stopped: the test database reported a problem"
            log.error("sandbox fault: %s", problem)
        except Exception:
            error = "Stopped by an error in Vouch"
            log.exception("job failed")
        if error:
            self._leave_nothing_open(job, error)
        queue.finish_job(self.db, job, error)
        log.info("unit %s", "failed" if error else "done", extra={"duration_ms": _ms(start)})
        return None

    def _steps(self, job: dict, steps: UnitSteps) -> None:
        for step in STEPS[STEPS.index(job["step"]) :]:
            self._check_stop(job)
            job["step"] = step
            queue.next_step(self.db, job["id"], step)
            start = time.perf_counter()
            getattr(steps, step)()
            log.info("step %s done", step, extra={"duration_ms": _ms(start)})

    @contextmanager
    def _evidence(self, job: dict, unit: dict):
        """Gives a function that opens the test database on first use, and always closes it."""
        opened: list[Evidence] = []
        lock = self.locks[unit["name"]]

        def open_once() -> Evidence:
            if not opened:
                lock.acquire()
                try:
                    harness = harnesses()[unit["name"]]
                    sandbox = self.sandboxes.open(harness)
                    stop = lambda: self._check_stop(job)  # noqa: E731
                    opened.append(Evidence(self.db, sandbox, unit, harness, sandbox.today(), stop))
                except BaseException:
                    lock.release()
                    raise
            return opened[0]

        try:
            yield open_once
            if opened:
                opened[0].sandbox.verify()
        finally:
            if opened:
                try:
                    opened[0].sandbox.close()
                finally:
                    lock.release()

    def _leave_nothing_open(self, job: dict, reason: str) -> None:
        """A rule that was not tested must say so (PRD 4.4: environment error)."""
        self.db.run(
            "UPDATE rule SET status = 'cannot_test', confidence = 'low', "
            "confidence_why = jsonb_build_array(%s::text) "
            "WHERE run_id = %s AND unit_id = %s AND status IN ('draft', 'testable')",
            [reason, job["run_id"], job["unit_id"]],
        )


def _ms(start: float) -> int:
    return round((time.perf_counter() - start) * 1000)

"""The worker: takes due jobs from the store and runs their steps, one checkpoint at a time.

One worker process per store, enforced by an exclusive lock on a file beside the store.
Holding that lock proves no other worker is alive, so at start every job left RUNNING by
another instance is requeued at once: nothing waits for a lease to time out.

Every start() is a new instance and every claim has its own name, "<instance>:<claim>".
A job thread writes only under the claim it was started with, so a thread that lost its
job (the worker was stopped and started again, or an operator requeued the job) cannot
commit over the thread that has it now.
"""

from __future__ import annotations

import fcntl
import logging
import os
import random
import signal
import threading
import time
import uuid

from outlast.backoff import Backoff
from outlast.errors import WorkerAlreadyRunning, classify
from outlast.redact import scrub
from outlast.store import DEAD, REJECTED, RETRY_WAIT, RUNNING, Job, JobStore, StepRow
from outlast.testing import crash
from outlast.workflow import DEFAULT_REGISTRY, Context, Park, Registry, StepSpec, to_json_value

log = logging.getLogger("outlast.worker")

OTHER_FAILURE_LIMIT = 5


class Worker:
    def __init__(
        self,
        store: JobStore,
        registry: Registry | None = None,
        *,
        pool_size: int = 2,
        backoff: Backoff | None = None,
        poll_interval: float = 0.5,
        lease_seconds: float = 60.0,
        grace_seconds: float = 30.0,
        seed: int | None = None,
    ) -> None:
        """poll_interval and grace_seconds are real seconds; lease and backoff times are
        on the store's clock."""
        self.store = store
        self.registry = registry or DEFAULT_REGISTRY
        self.pool_size = pool_size
        self.backoff = backoff or Backoff()
        self.poll_interval = poll_interval
        self.lease_seconds = lease_seconds
        self.grace_seconds = grace_seconds
        self.instance_id = uuid.uuid4().hex
        self._internal_errors: dict[str, int] = {}
        self._rng = random.Random(seed)
        self._stopping = threading.Event()
        self._wake = threading.Event()
        self._active: dict[str, threading.Thread] = {}
        self._active_lock = threading.Lock()
        self._loop: threading.Thread | None = None
        self._beat: threading.Thread | None = None
        self._lock_file = None

    # ---- lifecycle -----------------------------------------------------------------------

    def start(self) -> None:
        handle = open(f"{self.store.path}.lock", "a+")  # noqa: SIM115 - held for the worker's life
        try:
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            handle.close()
            raise WorkerAlreadyRunning(
                f"another worker holds {self.store.path}.lock; one worker per store"
            ) from exc
        self._lock_file = handle
        self._stopping.clear()
        # A step that outlived the last stop() still holds a claim of the old instance.
        self.instance_id = uuid.uuid4().hex
        recovered = self.store.void_foreign_leases(self.instance_id)
        if recovered:
            log.info("requeued %d job(s) left running by a previous worker", len(recovered))
        self._loop = threading.Thread(target=self._run_loop, name="outlast-loop", daemon=True)
        self._beat = threading.Thread(target=self._run_heartbeat, name="outlast-beat", daemon=True)
        self._loop.start()
        self._beat.start()

    def stop(self, grace_seconds: float | None = None) -> None:
        """Stop claiming, give running steps `grace_seconds` (real) to finish, release the lock."""
        if self._lock_file is None:
            return
        self._stopping.set()
        self._wake.set()
        if self._loop is not None:
            self._loop.join(timeout=5.0)
        deadline = time.monotonic() + (self.grace_seconds if grace_seconds is None else grace_seconds)
        for thread in list(self._active.values()):
            thread.join(timeout=max(0.0, deadline - time.monotonic()))
        if self._beat is not None:
            self._beat.join(timeout=2.0)
        with self._active_lock:
            self._active.clear()
        try:
            fcntl.flock(self._lock_file, fcntl.LOCK_UN)
        finally:
            self._lock_file.close()
            self._lock_file = None

    def run_forever(self) -> None:
        """Run until SIGTERM or SIGINT, then stop within the grace period."""
        asked = threading.Event()
        for sig in (signal.SIGTERM, signal.SIGINT):
            signal.signal(sig, lambda *_: asked.set())
        self.start()
        try:
            while not asked.wait(0.5):
                pass
        finally:
            self.stop()

    def wake(self) -> None:
        self._wake.set()

    @property
    def running(self) -> bool:
        return self._lock_file is not None and not self._stopping.is_set()

    # ---- loops ---------------------------------------------------------------------------

    def _far_future(self) -> float:
        return self.registry.largest_backoff_cap(self.backoff) * 2 + 60.0

    def _run_loop(self) -> None:
        while not self._stopping.is_set():
            try:
                self._dispatch()
            except Exception:  # the loop must outlive any one bad tick
                if self.store.closed:
                    return  # the store was closed under us: nothing more can be done here
                log.exception("worker loop tick failed")
            self._wake.wait(self.poll_interval)
            self._wake.clear()

    def _dispatch(self) -> None:
        with self._active_lock:
            for key in [k for k, t in self._active.items() if not t.is_alive()]:
                del self._active[key]
            free = self.pool_size - len(self._active)
            active = set(self._active)
        if free <= 0:
            return
        # Jobs this instance holds but no thread is running (a thread died without handing
        # its job back) are picked up again, under the same claim, before anything new.
        mine = self.instance_id + ":"
        picks = [
            (j.job_key, j.lease_owner) for j in self.store.list_jobs([RUNNING], limit=1000)
            if (j.lease_owner or "").startswith(mine) and j.job_key not in active
        ][:free]
        claim = f"{mine}{uuid.uuid4().hex[:12]}"
        picks += [
            (key, claim) for key in self.store.claim_due(
                claim, free - len(picks), self.lease_seconds, self._far_future(), exclude=active
            )
        ]
        for key, owner in picks:
            thread = threading.Thread(
                target=self._run_job, args=(key, owner), name=f"outlast-job-{key}", daemon=True
            )
            with self._active_lock:
                self._active[key] = thread
            thread.start()

    def _run_heartbeat(self) -> None:
        interval = max(0.05, self.store.clock.real(self.lease_seconds / 3))
        while not self._stopping.wait(interval):
            try:
                self.store.heartbeat(self.instance_id, self.lease_seconds)
            except Exception:
                if self.store.closed:
                    return
                log.exception("lease heartbeat failed")

    # ---- running a job -------------------------------------------------------------------

    def _run_job(self, job_key: str, me: str) -> None:
        """Run a job's steps under the claim `me` until it ends, waits, or is no longer ours."""
        try:
            while True:
                job = self.store.get(job_key)
                if job is None or job.state != RUNNING or job.lease_owner != me:
                    return
                if self._stopping.is_set():
                    self.store.release(job_key, me)
                    return
                flow = self.registry.get(job.method)
                if flow is None:
                    self.store.mark_dead(job_key, {
                        "type": "UnknownMethod",
                        "message": f"no workflow registered for method '{job.method}'",
                    }, owner=me)
                    return
                changed = self._workflow_changed(job, flow.steps)
                if changed:
                    self.store.mark_dead(job_key, {"type": "WorkflowChanged", "message": changed}, owner=me)
                    return
                if not self._run_step(job, flow.steps[job.cursor], me, last=job.cursor == len(flow.steps) - 1):
                    return
        except BaseException as exc:
            if self.store.closed:
                return  # closed mid-job: the step is not committed and runs again after a restart
            log.exception("job %s: internal error", job_key)
            try:
                self.store.rollback()
            except Exception:
                pass
            self._internal_error(job_key, me, exc)
        finally:
            self._wake.set()

    def _workflow_changed(self, job: Job, steps: list[StepSpec] | tuple[StepSpec, ...]) -> str | None:
        """Why this job cannot go on with the workflow now registered, or None. Steps added
        after the ones a job has reached are fine; a step it has reached that is gone or
        goes by another name is not: its stored outputs would feed the wrong step."""
        how = "Register the workflow it started with and requeue it, or cancel it and submit it again."
        if job.cursor >= len(steps):
            return (f"the job is at step {job.cursor + 1} but workflow '{job.method}' now has "
                    f"{len(steps)} step(s). {how}")
        for row in self.store.steps(job.job_key):
            now = steps[row.seq].name if row.seq < len(steps) else None
            if now != row.name:
                there = f"'{now}'" if now else "nothing"
                return (f"step {row.seq + 1} was recorded as '{row.name}' but workflow "
                        f"'{job.method}' now has {there} there. {how}")
        return None

    def _internal_error(self, job_key: str, me: str, exc: BaseException) -> None:
        """An error that is the worker's, not a step's: try the job again after a backoff,
        and rest it as dead once that has happened OTHER_FAILURE_LIMIT times in this process."""
        with self._active_lock:
            count = self._internal_errors[job_key] = self._internal_errors.get(job_key, 0) + 1
        try:
            if count >= OTHER_FAILURE_LIMIT:
                with self._active_lock:
                    self._internal_errors.pop(job_key, None)
                self.store.mark_dead(job_key, {
                    "type": "InternalError", "message": scrub(f"{type(exc).__name__}: {exc}")[:500],
                }, owner=me)
            else:
                delay = self.backoff.delay(count, self._rng)
                self.store.defer(job_key, me, self.store.clock.now() + delay, reason=type(exc).__name__)
        except Exception:
            if not self.store.closed:
                log.exception("job %s: could not hand it back after an internal error", job_key)

    def _run_step(self, job: Job, spec: StepSpec, me: str, *, last: bool) -> bool:
        """Run one attempt of one step. True means: carry on with the next step."""
        store, seq = self.store, job.cursor
        before = store.step(job.job_key, seq)
        if before is not None and before.attempts >= spec.max_attempts:
            # The last allowed attempt was already used (by a worker that died mid-step).
            error = before.last_error or {"type": "Exhausted"}
            return self._exhausted(job, seq, spec, error, last, me)
        row = store.step_begin(job.job_key, me, seq, spec.name)
        if row is None:
            return False
        crash.point("step.started")
        try:
            output = to_json_value(spec.fn(Context(store, job, spec, seq, row)), spec.name)
            crash.point("step.fn_returned")
            conn = store.begin()
            crash.point("step.before_commit")
            if last:
                crash.point("job.before_final")
            if not store.step_commit(conn, job.job_key, me, seq, output, last=last):
                store.rollback()  # cancelled while the step ran: discard its output and effect
                return False
            store.commit()
            crash.point("step.committed")
            return not last
        except Park as park:
            store.rollback()
            store.step_parked(job.job_key, me, seq, digest=park.digest, prompt=park.prompt)
            return False
        except BaseException as exc:  # a CancelledError or SystemExit from a step is a failed attempt too
            store.rollback()
            return self._failed(job, seq, spec, row, exc, last, me)

    def _failed(
        self, job: Job, seq: int, spec: StepSpec, row: StepRow, exc: BaseException, last: bool, me: str
    ) -> bool:
        kind = classify(exc)
        error = {"type": type(exc).__name__, "message": scrub(str(exc))[:500], "kind": kind}
        store = self.store
        if kind == "reject":
            reason = getattr(exc, "reason", str(exc))
            reason = scrub(reason) if isinstance(reason, str) else reason
            store.step_failed(job.job_key, me, seq, kind=kind,
                              error={"type": "Reject", "reason": reason}, to_state=REJECTED)
            return False
        if kind == "fatal":
            store.step_failed(job.job_key, me, seq, kind=kind, error=error, to_state=DEAD)
            return False
        if kind == "other" and row.other_failures + 1 >= OTHER_FAILURE_LIMIT:
            store.step_failed(job.job_key, me, seq, kind=kind, error=error, to_state=DEAD)
            return False
        if row.attempts >= spec.max_attempts:
            if spec.on_exhausted == "skip":
                store.step_note_failure(job.job_key, seq, kind=kind, error=error)
                return self._exhausted(job, seq, spec, error, last, me)
            store.step_failed(job.job_key, me, seq, kind=kind, error=error, to_state=DEAD)
            return False
        delay = (spec.backoff or self.backoff).delay(row.attempts, self._rng)
        store.step_failed(job.job_key, me, seq, kind=kind, error=error, to_state=RETRY_WAIT,
                          next_run_at=store.clock.now() + delay)
        return False

    def _exhausted(self, job: Job, seq: int, spec: StepSpec, error: dict, last: bool, me: str) -> bool:
        store = self.store
        if spec.on_exhausted == "skip":
            with store.tx() as conn:
                if not store.step_commit(conn, job.job_key, me, seq, {"skipped": True},
                                         last=last, skipped=True):
                    return False
            return not last
        if store.step(job.job_key, seq) is None:
            store.mark_dead(job.job_key, error, owner=me)
        else:
            store.step_failed(job.job_key, me, seq, kind="exhausted", error=error, to_state=DEAD)
        return False


def install_dev_logging() -> None:
    logging.basicConfig(
        level=os.environ.get("OUTLAST_LOG", "INFO"),
        format="%(asctime)s %(name)s %(levelname)s %(message)s",
    )

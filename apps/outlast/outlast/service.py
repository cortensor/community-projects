"""The worker's side of the wire: submit, status, cancel and watch, as plain functions.

Nothing here imports the A2A transport. Every method returns a dict and never raises,
because the transport caches a raised error against its key for good.

Requests:  submit {job_key, method, input, input_sha256}; the others {job_key, input_sha256}.
Replies:   {"state": <job state> | "UNKNOWN" | "CONFLICT" | "ERROR", ...}. A job reply
           carries job_key, input_sha256 and sender as stored here, so the sender can
           check it is looking at its own job. CONFLICT carries no result or error.
"""

from __future__ import annotations

import logging
import threading
import time
from typing import Any

from outlast.hashing import input_sha256
from outlast.store import RUNNING, JobStore

log = logging.getLogger("outlast.service")


class JobService:
    def __init__(self, store: JobStore, worker: Any = None) -> None:
        self.store = store
        self.worker = worker
        self._watch_lock = threading.Lock()
        self._watch_generation: dict[str, int] = {}
        self._watching: dict[str, int] = {}

    # ---- helpers -------------------------------------------------------------------------

    @staticmethod
    def _error(exc: Exception, job_key: Any = None) -> dict:
        log.warning("request failed: %s", type(exc).__name__)
        reply = {"state": "ERROR", "retryable": True, "error_type": type(exc).__name__}
        if isinstance(job_key, str):
            reply["job_key"] = job_key
        return reply

    @staticmethod
    def _refused(error_type: str, job_key: Any = None) -> dict:
        reply = {"state": "ERROR", "retryable": False, "error_type": error_type}
        if isinstance(job_key, str):
            reply["job_key"] = job_key
        return reply

    def _snapshot(self, job_key: str) -> dict | None:
        """The store's wire snapshot plus `fraction`: how much of the workflow is finished."""
        snapshot = self.store.snapshot(job_key)
        if snapshot is not None:
            snapshot["fraction"] = self.progress_of(snapshot)
        return snapshot

    def _look(self, params: Any, from_agent: str) -> tuple[dict | None, dict | None]:
        """(snapshot, None) for the caller's own job, else (None, early reply)."""
        if not isinstance(params, dict) or not isinstance(params.get("job_key"), str):
            return None, self._refused("bad_request")
        job_key = params["job_key"]
        snapshot = self._snapshot(job_key)
        if snapshot is None:
            return None, {"state": "UNKNOWN", "job_key": job_key}
        claimed = params.get("input_sha256")
        if snapshot["sender"] != from_agent or (claimed and claimed != snapshot["input_sha256"]):
            return None, self._conflict(snapshot)
        return snapshot, None

    @staticmethod
    def _conflict(snapshot: dict) -> dict:
        return {
            "state": "CONFLICT",
            "job_key": snapshot["job_key"],
            "input_sha256": snapshot["input_sha256"],
            "sender": snapshot["sender"],
        }

    # ---- operations ----------------------------------------------------------------------

    def submit(self, params: Any, from_agent: str) -> dict:
        job_key = params.get("job_key") if isinstance(params, dict) else None
        try:
            if not isinstance(params, dict):
                return self._refused("bad_request")
            try:
                method, payload = params["method"], params["input"]
                digest = input_sha256(method, payload)
                if params.get("input_sha256") and params["input_sha256"] != digest:
                    return self._refused("hash_mismatch", job_key)
                accepted = self.store.accept(job_key, from_agent, method, payload)
            except (KeyError, TypeError, ValueError):
                return self._refused("bad_request", job_key)
            snapshot = self._snapshot(accepted.job.job_key)
            assert snapshot is not None
            if accepted.conflict:
                return self._conflict(snapshot)
            if self.worker is not None:
                self.worker.wake()
            return snapshot
        except Exception as exc:
            return self._error(exc, job_key)

    def status(self, params: Any, from_agent: str) -> dict:
        try:
            snapshot, early = self._look(params, from_agent)
            return early if snapshot is None else snapshot  # type: ignore[return-value]
        except Exception as exc:
            return self._error(exc, params.get("job_key") if isinstance(params, dict) else None)

    def cancel(self, params: Any, from_agent: str) -> dict:
        try:
            snapshot, early = self._look(params, from_agent)
            if snapshot is None:
                return early  # type: ignore[return-value]
            self.store.cancel(snapshot["job_key"])
            return self._snapshot(snapshot["job_key"])  # type: ignore[return-value]
        except Exception as exc:
            return self._error(exc, params.get("job_key") if isinstance(params, dict) else None)

    def watch(
        self,
        params: Any,
        from_agent: str,
        cancel_event: threading.Event,
        max_seconds: float = 120.0,
    ) -> dict:
        """A live view of one job. Blocks only while the job is RUNNING, for at most
        `max_seconds` on the store's clock, and gives way to a newer watch of the same job.
        It is never needed for correctness: status tells the same truth."""
        job_key = params.get("job_key") if isinstance(params, dict) else None
        generation = None
        try:
            snapshot, early = self._look(params, from_agent)
            if snapshot is None:
                return early  # type: ignore[return-value]
            if snapshot["state"] != RUNNING:
                return {**snapshot, "watch_end": "state"}
            with self._watch_lock:
                generation = self._watch_generation.get(job_key, 0) + 1
                self._watch_generation[job_key] = generation
                self._watching[job_key] = self._watching.get(job_key, 0) + 1
            deadline = time.monotonic() + self.store.clock.real(max_seconds)
            while True:
                snapshot, early = self._look(params, from_agent)
                if snapshot is None:
                    return early  # type: ignore[return-value]
                if snapshot["state"] != RUNNING:
                    return {**snapshot, "watch_end": "state"}
                if cancel_event.is_set():
                    return {**snapshot, "watch_end": "cancelled"}
                if self._watch_generation.get(job_key) != generation:
                    return {**snapshot, "watch_end": "superseded"}
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    return {**snapshot, "watch_end": "timeout"}
                self.store.wait_change(job_key, snapshot["version"], min(remaining, 0.1))
        except Exception as exc:
            return self._error(exc, job_key)
        finally:
            if generation is not None:
                with self._watch_lock:
                    left = self._watching.get(job_key, 1) - 1
                    if left > 0:
                        self._watching[job_key] = left
                    else:
                        self._watching.pop(job_key, None)

    def progress_of(self, snapshot: dict) -> float:
        """Fraction of the workflow's steps finished: the same number in status replies and
        in the live view."""
        if snapshot["state"] == "DONE":
            return 1.0
        registry = getattr(self.worker, "registry", None)
        flow = registry.get(snapshot["method"]) if registry is not None else None
        total = len(flow.steps) if flow is not None else max(snapshot["cursor"] + 1, 1)
        within = snapshot.get("progress") or 0.0
        return max(0.0, min(1.0, (snapshot["cursor"] + within) / total))

    def open_watches(self) -> int:
        with self._watch_lock:
            return sum(self._watching.values())

"""The one place Outlast touches OpenMinion's A2A transport.

`openminion.modules.a2a` is documented (docs/a2a-remote.md) but is not on OpenMinion's
list of stable imports, so every use of it lives in this file and upstream canary tests
watch for changes. Only public names are used: no attribute starting with an underscore.

How each A2A primitive is used, and why:

  call  outlast.submit / outlast.status / outlast.cancel   the correctness path
  job   outlast.watch                                       an optional live view only

Submit is a call, not a job, because on 0.1.27 a replayed job ignores both the sender and
the arguments (so a conflicting duplicate cannot be detected), while calls bind both.
"""

from __future__ import annotations

import ipaddress
import logging
import threading
from collections import deque
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import httpx
from openminion.modules.a2a.errors import A2AError
from openminion.modules.a2a.models import Envelope
from openminion.modules.a2a.runtime import A2ARuntime
from openminion.modules.a2a.storage.store import SQLiteStateStore
from openminion.modules.a2a.transport import A2AHTTPServer, HTTPTransport

from outlast.protocol import CANCEL, STATUS, SUBMIT, WATCH, Unreachable, WatchFailed, WatchView
from outlast.service import JobService

log = logging.getLogger("outlast.a2a")

__all__ = ["A2AClient", "A2AWorkerEndpoint", "Unreachable", "WatchFailed", "WatchView"]

CAPABILITY = "outlast."


class _BoundedAudit:
    """An audit store that keeps only the latest records.

    OpenMinion's MemoryAuditStore keeps 14 days in memory; every status poll adds two
    records, so a long-running worker would grow without limit.
    """

    def __init__(self, keep: int = 2000) -> None:
        self._rows: deque = deque(maxlen=keep)
        self._lock = threading.Lock()

    def append_audit(self, record: Any) -> None:
        with self._lock:
            self._rows.append(record)

    def query_audit(self, filter_by: dict | None = None) -> list:
        with self._lock:
            return list(self._rows)

    def close(self) -> None:
        pass


def _refused(error_type: str) -> dict:
    return {"state": "ERROR", "retryable": False, "error_type": error_type}


def _is_loopback(host: str) -> bool:
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


class A2AWorkerEndpoint:
    """Serves a JobService over OpenMinion A2A HTTP.

    The A2A state store is its own SQLite file, separate from the job store: it holds only
    A2A's idempotency rows and the records of open watches.
    """

    def __init__(
        self,
        service: JobService,
        *,
        agent_id: str,
        a2a_db: str | Path,
        token: str,
        host: str = "127.0.0.1",
        port: int = 18790,
        watch_max_seconds: float = 120.0,
        heartbeat_interval: float = 5.0,
        stale_heartbeat_sec: int = 300,
        max_state_bytes: int = 64 * 1024 * 1024,
        public: bool = False,
    ) -> None:
        """heartbeat_interval is in real seconds, like A2A's own stale limit.

        The port speaks plain HTTP, so its token would cross a network in clear. A host
        other than this machine's own loopback address is refused unless `public=True`,
        which says something in front of the port (a tunnel, a platform's TLS proxy)
        carries the traffic.

        OpenMinion 0.1.27 never prunes its idempotency records and every status poll adds
        one. Nothing in the A2A state file is needed after a restart (jobs live in the job
        store, and a replayed submit is a no-op there), so when the file is larger than
        max_state_bytes at start it is replaced with a new one."""
        if not token or not token.strip():
            raise ValueError("the A2A endpoint requires a non-empty token")
        if not public and not _is_loopback(host):
            raise ValueError(
                f"refusing to listen on {host}: the A2A port speaks plain HTTP and its token would "
                "cross the network in clear. Keep it on 127.0.0.1 behind a tunnel, or pass "
                "public=True if a TLS proxy stands in front of it."
            )
        self.service = service
        self.agent_id = agent_id
        self.a2a_db = Path(a2a_db)
        self.token = token
        self.host = host
        self.port = port
        self.watch_max_seconds = watch_max_seconds
        self.heartbeat_interval = heartbeat_interval
        self.stale_heartbeat_sec = stale_heartbeat_sec
        self.max_state_bytes = max_state_bytes
        self.state_rotations = 0
        self.runtime: A2ARuntime | None = None
        self._server: A2AHTTPServer | None = None
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []

    def start(self) -> None:
        self.a2a_db.parent.mkdir(parents=True, exist_ok=True)
        self._rotate_state_if_oversized()
        self.runtime = A2ARuntime(
            state_store=SQLiteStateStore(str(self.a2a_db)),
            audit_store=_BoundedAudit(),  # type: ignore[arg-type]
            recovery_stale_heartbeat_sec=self.stale_heartbeat_sec,
        )
        self.runtime.register_agent(
            self.agent_id, [CAPABILITY], self._handle_call, job_handler=self._handle_job
        )
        self._server = A2AHTTPServer((self.host, self.port), runtime=self.runtime, token=self.token)
        self.port = self._server.server_address[1]
        self._stop.clear()
        self._threads = [
            threading.Thread(target=self._server.serve_forever, name="outlast-a2a-http", daemon=True),
            threading.Thread(target=self._keep_heartbeats, name="outlast-a2a-keeper", daemon=True),
        ]
        for thread in self._threads:
            thread.start()

    def _rotate_state_if_oversized(self) -> None:
        files = [self.a2a_db] + [self.a2a_db.with_name(self.a2a_db.name + tail) for tail in ("-wal", "-shm")]
        size = sum(f.stat().st_size for f in files if f.exists())
        if size <= self.max_state_bytes:
            return
        log.warning("A2A state file is %d bytes (limit %d): starting a new one", size, self.max_state_bytes)
        for f in files:
            f.unlink(missing_ok=True)
        self.state_rotations += 1

    def stop(self) -> None:
        self._stop.set()
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        for thread in self._threads:
            thread.join(timeout=5.0)
        self._threads = []
        if self.runtime is not None:
            self.runtime.close()
            self.runtime = None

    # Handlers return a dict and never raise: A2A caches a raised error under its key for
    # good, with only its message.

    def _handle_call(self, envelope: Envelope) -> dict:
        try:
            if envelope.method == SUBMIT:
                return self.service.submit(envelope.params, envelope.from_agent)
            if envelope.method == STATUS:
                return self.service.status(envelope.params, envelope.from_agent)
            if envelope.method == CANCEL:
                return self.service.cancel(envelope.params, envelope.from_agent)
            return _refused("unknown_method")
        except Exception as exc:
            log.exception("call handler failed")
            return {"state": "ERROR", "retryable": True, "error_type": type(exc).__name__}

    def _handle_job(self, envelope: Envelope, cancel_event: threading.Event) -> dict:
        try:
            if envelope.method != WATCH:
                return _refused("jobs_carry_only_the_live_view")
            return self.service.watch(
                envelope.params, envelope.from_agent, cancel_event, self.watch_max_seconds
            )
        except Exception as exc:
            log.exception("watch handler failed")
            return {"state": "ERROR", "retryable": True, "error_type": type(exc).__name__}

    def _keep_heartbeats(self) -> None:
        """Refresh heartbeat_at on this endpoint's open watches.

        Without this, on 0.1.27 any second process that opens the A2A store (the read-only
        `a2actl agents list` is enough) marks a job older than the stale limit as failed
        and its result is thrown away. The same pass copies the job's current step and
        progress into the A2A job record, which is what the sender's live view reads.
        """
        while not self._stop.wait(self.heartbeat_interval):
            runtime = self.runtime
            if runtime is None:
                return
            try:
                open_jobs = runtime.list_jobs({"states": ["PENDING", "RUNNING"], "limit": 500})
                for job in open_jobs:
                    if job.agent_id != self.agent_id or job.method != WATCH:
                        continue
                    now = datetime.now(UTC).isoformat()
                    patch: dict[str, Any] = {"heartbeat_at": now, "updated_at": now}
                    job_key = job.idempotency_key.rsplit("~w", 1)[0]
                    snapshot = self.service.store.snapshot(job_key)
                    if snapshot is not None and snapshot["step"]:
                        patch["current_step"] = snapshot["step"]
                        patch["progress"] = self.service.progress_of(snapshot)
                    runtime.state_store.update_job(job.task_id, patch)
            except Exception:
                log.exception("heartbeat keeper pass failed")


class A2AClient:
    """The sender's side: turns Outlast requests into A2A envelopes and back."""

    def __init__(
        self, base_url: str, token: str, *, from_agent: str, to_agent: str, timeout_ms: int = 30_000
    ) -> None:
        self.from_agent = from_agent
        self.to_agent = to_agent
        self.timeout_ms = timeout_ms
        self.transport = HTTPTransport(base_url, token)

    def _envelope(self, kind: str, method: str, a2a_key: str, params: dict) -> Envelope:
        return Envelope.new(
            from_agent=self.from_agent, to_agent=self.to_agent, to_capability=None, type=kind,
            method=method, params=params, idempotency_key=a2a_key, timeout_ms=self.timeout_ms,
        )

    @staticmethod
    def _sort_error(exc: A2AError) -> dict:
        """Turn an A2A error into a reply, or raise Unreachable if nothing of the worker's
        came back."""
        if isinstance(exc.__cause__, httpx.HTTPError):
            raise Unreachable(exc.message) from exc
        if "status_code" in exc.details:  # an error page from a proxy or tunnel, not from A2A
            raise Unreachable(exc.message) from exc
        if exc.code == "IDEMPOTENCY_CONFLICT":
            return {"state": "A2A_KEY_CONFLICT"}
        error_type = exc.code
        if error_type == "INTERNAL_ERROR" and "token" in exc.message.lower():
            error_type = "UNAUTHORIZED"
        return {"state": "ERROR", "retryable": True, "error_type": error_type}

    def call(self, method: str, a2a_key: str, params: dict) -> dict:
        """Send a call and return the worker's reply dict.

        An A2A-level failure comes back as {"state": "ERROR", ...}; a key reused with other
        arguments as {"state": "A2A_KEY_CONFLICT"}. Raises Unreachable when no answer came.
        """
        try:
            reply = self.transport.call(self._envelope("call", method, a2a_key, params))
        except A2AError as exc:
            return self._sort_error(exc)
        body = reply.params
        data = body.get("data")
        if body.get("ok") and isinstance(data, dict) and "state" in data:
            return data
        # ok=False covers a cached failure, IN_PROGRESS (the first attempt has not finished,
        # or its process died mid-handler) and OUTCOME_UNKNOWN.
        return {"state": "ERROR", "retryable": True, "error_type": str(body.get("status") or "BAD_REPLY")}

    def watch_start(self, a2a_key: str, params: dict) -> str:
        try:
            return self.transport.job_start(self._envelope("job.start", WATCH, a2a_key, params))
        except A2AError as exc:
            sorted_error = self._sort_error(exc)
            raise WatchFailed(str(sorted_error.get("error_type") or sorted_error["state"])) from exc

    def watch_poll(self, task_id: str) -> WatchView:
        try:
            job = self.transport.job_status(task_id)
        except A2AError as exc:
            self._sort_error(exc)
            return WatchView(done=False, failed=True, step="", progress=0.0, reply=None)
        if job.state == "SUCCESS":
            reply = job.result_inline if isinstance(job.result_inline, dict) else None
            return WatchView(done=True, failed=reply is None, step=job.current_step,
                             progress=job.progress, reply=reply)
        failed = job.state in ("FAILED", "CANCELED")
        return WatchView(done=False, failed=failed, step=job.current_step, progress=job.progress,
                         reply=None)


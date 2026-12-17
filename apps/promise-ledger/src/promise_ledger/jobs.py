"""Thread-safe single-flight job runner and interactive Human-in-the-Loop ApprovalBroker."""

from __future__ import annotations

import hashlib
import json
import sys
import threading
import time
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from http import HTTPStatus
from pathlib import Path
from typing import Any


class UserFacingError(Exception):
    """Error safe to serialize directly to UI clients without internal paths or traces."""

    def __init__(
        self,
        code: str,
        message: str,
        status: HTTPStatus = HTTPStatus.BAD_REQUEST,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status = status


@dataclass
class WebAppContext:
    """Shared filesystem roots and configuration for Promise Ledger Web UI."""

    data_dir: Path
    outbox_dir: Path
    corpus_dir: Path
    ledger_name: str = "default"
    default_as_of: date = date(2026, 12, 16)
    init_lock: threading.Lock = field(default_factory=threading.Lock)

    @property
    def db_path(self) -> Path:
        return self.data_dir / f"{self.ledger_name}.db"


@dataclass
class PendingApproval:
    """Server-owned dangerous tool invocation paused awaiting human decision."""

    approval_id: str
    job_id: str
    tool: str
    recipient: str
    requested_by: str
    commitment_id: str
    target_path: str
    jail: str
    overwrites: bool
    existing_bytes: int | None
    preview_text: str
    preview_bytes: int
    preview_sha256: str
    args_sha256: str
    created_at_mono: float
    expires_at_mono: float
    event: threading.Event = field(default_factory=threading.Event)
    decision: str | None = None

    def to_public(self) -> dict[str, Any]:
        remaining = max(0, int(round(self.expires_at_mono - time.monotonic())))
        return {
            "approval_id": self.approval_id,
            "job_id": self.job_id,
            "tool": self.tool,
            "recipient": self.recipient,
            "requested_by": self.requested_by,
            "commitment_id": self.commitment_id,
            "target_path": self.target_path,
            "jail": self.jail,
            "overwrites": self.overwrites,
            "existing_bytes": self.existing_bytes,
            "preview_text": self.preview_text,
            "preview_bytes": self.preview_bytes,
            "preview_sha256": self.preview_sha256,
            "args_sha256": self.args_sha256,
            "expires_in_s": remaining,
        }


@dataclass
class JobRecord:
    """Tracked async job state with bounded event log."""

    job_id: str
    kind: str
    mode: str
    status: str = "running"
    events: list[dict[str, Any]] = field(default_factory=list)
    pending_approval: PendingApproval | None = None
    result: dict[str, Any] | None = None
    error: dict[str, str] | None = None
    _next_seq: int = 1


_MAX_JOBS = 20
_MAX_EVENTS_PER_JOB = 500


class ApprovalBroker:
    """Thread-safe pause/resume gate backing guarded_approval_callback(prompt_fn=...)."""

    def __init__(self, runner: JobRunner) -> None:
        self._runner = runner
        self._lock = threading.Lock()
        self._pending: dict[str, PendingApproval] = {}

    def request(
        self,
        *,
        job_id: str,
        recipient: str = "",
        requested_by: str,
        tool_name: str,
        args: dict[str, Any],
        approval_id: str,
        outbox_dir: Path,
        budget_left_s: float = 120.0,
    ) -> bool:
        """Pause the calling job thread until a human approves, denies, or TTL expires."""
        canonical_args = json.dumps(args, sort_keys=True, separators=(",", ":"))
        args_sha = hashlib.sha256(canonical_args.encode("utf-8")).hexdigest()

        cid = str(args.get("commitment_id") or "")
        preview = str(args.get("text") or "")
        preview_bytes = len((preview.strip() + "\n").encode("utf-8"))
        preview_sha = hashlib.sha256((preview.strip() + "\n").encode("utf-8")).hexdigest()

        overwrites = False
        existing_bytes: int | None = None
        if cid:
            candidate = outbox_dir / f"{cid}.md"
            try:
                if candidate.is_file():
                    overwrites = True
                    existing_bytes = candidate.stat().st_size
            except OSError:
                pass

        now_m = time.monotonic()
        ttl_s = max(1.0, min(120.0, budget_left_s))
        record = PendingApproval(
            approval_id=approval_id,
            job_id=job_id,
            tool=tool_name,
            recipient=recipient,
            requested_by=requested_by,
            commitment_id=cid,
            target_path=f"outbox/{cid}.md" if cid else "outbox/",
            jail="outbox/ only · enforced server-side",
            overwrites=overwrites,
            existing_bytes=existing_bytes,
            preview_text=preview,
            preview_bytes=preview_bytes,
            preview_sha256=preview_sha,
            args_sha256=args_sha,
            created_at_mono=now_m,
            expires_at_mono=now_m + ttl_s,
        )

        with self._lock:
            self._pending[approval_id] = record

        self._runner.set_pending_approval(job_id, record)
        self._runner.append_event(
            job_id,
            "approval_requested",
            f"Approval requested: {tool_name}",
            f"target={record.target_path} bytes={preview_bytes}",
        )

        record.event.wait(timeout=ttl_s)

        with self._lock:
            if record.decision is None:
                record.decision = "expired"
                expired = True
            else:
                expired = record.decision == "expired"
            decision = record.decision
            self._pending.pop(approval_id, None)

        self._runner.clear_pending_approval(job_id)
        if expired:
            self._runner.append_event(
                job_id,
                "approval_resolved",
                "Approval expired",
                "DENIED · expired · 0 bytes written",
            )
            return False

        return decision == "approve"

    def decide(self, approval_id: str, *, decision: str, args_sha256: str) -> dict[str, Any]:
        """Resolve an active PendingApproval once with strict args_sha256 matching."""
        if decision not in {"approve", "deny"}:
            raise UserFacingError(
                "invalid_decision",
                "Decision must be 'approve' or 'deny'.",
                HTTPStatus.BAD_REQUEST,
            )

        with self._lock:
            record = self._pending.get(approval_id)
            if record is None:
                raise UserFacingError(
                    "approval_not_found",
                    "Approval request does not exist or is already resolved.",
                    HTTPStatus.NOT_FOUND,
                )
            if record.decision is not None:
                raise UserFacingError(
                    "approval_already_decided",
                    "Approval request has already been decided.",
                    HTTPStatus.CONFLICT,
                )
            if time.monotonic() > record.expires_at_mono:
                record.decision = "expired"
                record.event.set()
                raise UserFacingError(
                    "approval_expired",
                    "Approval request expired before decision.",
                    HTTPStatus.CONFLICT,
                )
            if args_sha256 != record.args_sha256:
                raise UserFacingError(
                    "args_hash_mismatch",
                    "Approval payload hash does not match preview.",
                    HTTPStatus.CONFLICT,
                )

            record.decision = decision
            record.event.set()
            job_id = record.job_id

        label = "Human approved write" if decision == "approve" else "Human denied write"
        detail = (
            f"id={approval_id} sha256={record.preview_sha256[:12]}"
            if decision == "approve"
            else f"id={approval_id} · 0 bytes · outbox unchanged"
        )
        self._runner.append_event(job_id, "approval_resolved", label, detail)
        return {
            "approval_id": approval_id,
            "decision": decision,
            "allowed": decision == "approve",
        }


class JobRunner:
    """Single-flight background job coordinator that never holds locks across I/O."""

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._jobs: dict[str, JobRecord] = {}
        self._order: list[str] = []
        self._active_job_id: str | None = None

    def is_busy(self) -> bool:
        with self._lock:
            return self._active_job_id is not None

    def append_event(self, job_id: str, kind: str, label: str, detail: str = "") -> None:
        ts = datetime.now(UTC).strftime("%H:%M:%S")
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            seq = job._next_seq
            job._next_seq += 1
            job.events.append(
                {
                    "seq": seq,
                    "t": ts,
                    "kind": kind,
                    "label": label,
                    "detail": detail,
                }
            )
            if len(job.events) > _MAX_EVENTS_PER_JOB:
                job.events = job.events[-_MAX_EVENTS_PER_JOB:]

    def set_pending_approval(self, job_id: str, pending: PendingApproval) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is not None:
                job.status = "awaiting_approval"
                job.pending_approval = pending

    def clear_pending_approval(self, job_id: str) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is not None:
                job.pending_approval = None
                if job.status == "awaiting_approval":
                    job.status = "running"

    def start_job(
        self,
        *,
        kind: str,
        mode: str,
        worker: Callable[[str], dict[str, Any]],
    ) -> dict[str, Any]:
        job_id = "job-" + uuid.uuid4().hex[:10]
        with self._lock:
            if self._active_job_id is not None:
                raise UserFacingError(
                    "job_busy",
                    "Another job is currently running. Wait for it to finish.",
                    HTTPStatus.CONFLICT,
                )
            record = JobRecord(job_id=job_id, kind=kind, mode=mode)
            self._jobs[job_id] = record
            self._order.append(job_id)
            while len(self._order) > _MAX_JOBS:
                old_id = self._order.pop(0)
                if old_id != self._active_job_id:
                    self._jobs.pop(old_id, None)
            self._active_job_id = job_id

        def _run() -> None:
            try:
                res = worker(job_id)
                self.append_event(job_id, "result", f"{kind} complete", "")
                with self._lock:
                    job = self._jobs.get(job_id)
                    if job is not None:
                        job.status = "completed"
                        job.result = res
            except UserFacingError as exc:
                self.append_event(job_id, "provider_error", exc.code, exc.message)
                with self._lock:
                    job = self._jobs.get(job_id)
                    if job is not None:
                        job.status = "failed"
                        job.error = {"code": exc.code, "message": exc.message}
            except Exception as exc:
                err_id = uuid.uuid4().hex[:8]
                sys.stderr.write(
                    f"[promise-ledger] job {job_id} error ({err_id}): {type(exc).__name__}\n"
                )
                self.append_event(
                    job_id,
                    "provider_error",
                    "Execution failed",
                    f"Internal error ref={err_id}",
                )
                with self._lock:
                    job = self._jobs.get(job_id)
                    if job is not None:
                        job.status = "failed"
                        job.error = {
                            "code": "job_failed",
                            "message": f"Execution failed (ref {err_id}).",
                        }
            finally:
                with self._lock:
                    if self._active_job_id == job_id:
                        self._active_job_id = None

        thread = threading.Thread(target=_run, name=f"pl-{job_id}", daemon=True)
        thread.start()
        return {"job_id": job_id, "kind": kind, "mode": mode, "status": "running"}

    def get_job(self, job_id: str, *, since: int = 0) -> dict[str, Any]:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                raise UserFacingError(
                    "job_not_found",
                    "Requested job does not exist.",
                    HTTPStatus.NOT_FOUND,
                )
            events = [dict(ev) for ev in job.events if int(ev["seq"]) > since]
            pending = job.pending_approval.to_public() if job.pending_approval else None
            return {
                "job_id": job.job_id,
                "kind": job.kind,
                "mode": job.mode,
                "status": job.status,
                "events": events,
                "pending_approval": pending,
                "result": job.result,
                "error": job.error,
            }

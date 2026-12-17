"""Thread-safe graphical approval bridge between runtime workers and the GUI."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any, Literal

from minion_xray.models import ApprovalDecision, WSEvent, WSEventType

logger = logging.getLogger(__name__)


def utc_now_iso() -> str:
    """Return the current UTC timestamp in ISO-8601 Z form."""

    return datetime.now(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


@dataclass(frozen=True, slots=True)
class ApprovalRequestPayload:
    """One pending tool approval surfaced to the graphical UI."""

    approval_id: str
    run_id: str
    turn_id: str
    source: Literal["workbench", "doctor"]
    tool_name: str
    args: dict[str, Any]
    risk_summary: str


@dataclass(slots=True)
class _PendingApproval:
    payload: ApprovalRequestPayload
    event: threading.Event = field(default_factory=threading.Event)
    decision: ApprovalDecision | None = None
    resolved: bool = False


class ApprovalHub:
    """Coordinate blocking worker threads with non-blocking GUI decisions."""

    def __init__(
        self,
        emit_event: Callable[[WSEvent], None] | None = None,
        default_timeout_s: float = 120.0,
    ) -> None:
        if default_timeout_s < 0:
            raise ValueError("default_timeout_s must be non-negative")
        self._emit_event = emit_event
        self.default_timeout_s = float(default_timeout_s)
        self._lock = threading.RLock()
        self._pending: dict[str, _PendingApproval] = {}

    def _emit(self, event_type: WSEventType, run_id: str, payload: dict[str, object]) -> None:
        if self._emit_event is None:
            return
        try:
            self._emit_event(
                WSEvent(type=event_type, ts=utc_now_iso(), run_id=run_id, payload=payload)
            )
        except Exception:  # noqa: BLE001 - event delivery must never deadlock a worker
            logger.warning("Failed to emit %s event", event_type, exc_info=True)

    @staticmethod
    def _requested_payload(payload: ApprovalRequestPayload) -> dict[str, object]:
        return {
            "approval_id": payload.approval_id,
            "turn_id": payload.turn_id,
            "source": payload.source,
            "tool_name": payload.tool_name,
            "args": dict(payload.args),
            "risk_summary": payload.risk_summary,
        }

    def request_approval(
        self,
        payload: ApprovalRequestPayload,
        *,
        timeout_s: float | None = None,
    ) -> ApprovalDecision:
        """Block the calling worker thread until a decision arrives or time expires.

        Must be called from a worker thread, never from the event loop thread.
        """

        entry = _PendingApproval(payload=payload)
        with self._lock:
            if payload.approval_id in self._pending:
                raise ValueError(f"Approval already pending: {payload.approval_id}")
            self._pending[payload.approval_id] = entry
        self._emit(
            WSEventType.WORKBENCH_APPROVAL_REQUESTED,
            payload.run_id,
            self._requested_payload(payload),
        )
        timeout = self.default_timeout_s if timeout_s is None else float(timeout_s)
        woken = entry.event.wait(max(0.0, timeout))
        if not woken:
            self._finalize(payload.approval_id, "deny")
        return entry.decision if entry.decision is not None else "deny"

    def _finalize(self, approval_id: str, decision: ApprovalDecision) -> bool:
        with self._lock:
            entry = self._pending.get(approval_id)
            if entry is None or entry.resolved:
                return False
            entry.resolved = True
            entry.decision = decision
            self._pending.pop(approval_id, None)
        run_id = entry.payload.run_id
        self._emit(
            WSEventType.WORKBENCH_APPROVAL_RESOLVED,
            run_id,
            {"approval_id": approval_id, "decision": decision},
        )
        entry.event.set()
        return True

    def resolve(self, approval_id: str, decision: ApprovalDecision) -> bool:
        """Resolve a pending approval; returns ``False`` when unknown or resolved."""

        if decision not in ("allow_once", "deny"):
            raise ValueError(f"Unsupported approval decision: {decision!r}")
        return self._finalize(approval_id, decision)

    def cancel_run_approvals(self, run_id: str) -> int:
        """Immediately deny every pending approval associated with ``run_id``."""

        with self._lock:
            ids = [
                approval_id
                for approval_id, entry in self._pending.items()
                if entry.payload.run_id == run_id
            ]
        return sum(1 for approval_id in ids if self._finalize(approval_id, "deny"))

    def cancel_all(self) -> int:
        """Immediately deny every pending approval to avoid shutdown deadlocks."""

        with self._lock:
            ids = list(self._pending)
        return sum(1 for approval_id in ids if self._finalize(approval_id, "deny"))

    def pending_approvals(self, run_id: str | None = None) -> list[ApprovalRequestPayload]:
        """Return snapshots of pending approval requests in registration order."""

        with self._lock:
            entries = list(self._pending.values())
        return [
            entry.payload for entry in entries if run_id is None or entry.payload.run_id == run_id
        ]


__all__ = ["ApprovalHub", "ApprovalRequestPayload", "utc_now_iso"]

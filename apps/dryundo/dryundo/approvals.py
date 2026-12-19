"""Synchronous approval gate.

OpenMinion calls ``approval_callback(tool_name, args, approval_id)`` and
expects a plain bool. A browser decision sets a threading.Event. A timeout
denies. Only ``apply_migration`` may be approved.
"""

from __future__ import annotations

import threading
from typing import Any


class ApprovalBridge:
    def __init__(self, timeout_seconds: float = 300.0) -> None:
        self.timeout_seconds = timeout_seconds
        self._lock = threading.Lock()
        self._pending: dict[str, dict[str, Any]] = {}

    def wait_for_decision(self, tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        if tool_name != "apply_migration":
            self._remember(approval_id, tool_name, args, decision="deny")
            return False
        event = threading.Event()
        with self._lock:
            self._pending[approval_id] = {
                "event": event,
                "tool_name": tool_name,
                "args": dict(args),
                "decision": None,
            }
        signaled = event.wait(self.timeout_seconds)
        with self._lock:
            decision = self._pending.get(approval_id, {}).get("decision")
        if not signaled or decision != "approve":
            with self._lock:
                slot = self._pending.get(approval_id)
                if slot is not None and slot.get("decision") is None:
                    slot["decision"] = "deny"
            return False
        return True

    def decide(self, approval_id: str, decision: str) -> bool:
        if decision not in {"approve", "deny"}:
            raise ValueError("decision must be approve or deny")
        with self._lock:
            slot = self._pending.get(approval_id)
            if slot is None:
                return False
            slot["decision"] = decision
            slot["event"].set()
            return True

    def _remember(
        self, approval_id: str, tool_name: str, args: dict[str, Any], *, decision: str
    ) -> None:
        event = threading.Event()
        event.set()
        with self._lock:
            self._pending[approval_id] = {
                "event": event,
                "tool_name": tool_name,
                "args": dict(args),
                "decision": decision,
            }

    def snapshot(self, approval_id: str) -> dict[str, Any] | None:
        with self._lock:
            slot = self._pending.get(approval_id)
            if slot is None:
                return None
            return {
                "tool_name": slot["tool_name"],
                "args": dict(slot["args"]),
                "decision": slot["decision"],
            }

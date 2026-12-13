"""Telemetry recorder for OpenMinion 0.1 building-block diagnostics."""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import openminion

from premortem_minion.models import TelemetryEvent
from premortem_minion.security import redact_secrets


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


class SDKTelemetryRecorder:
    """Captures every OpenMinion tool, approval, memory, subagent, and friction event."""

    def __init__(self) -> None:
        self.sdk_version: str = str(getattr(openminion, "__version__", "unknown"))
        self.events: list[TelemetryEvent] = []

    def record_tool_call(
        self,
        *,
        tool_name: str,
        scope: str,
        idempotent: bool,
        duration_ms: float,
        ok: bool,
        summary: str,
    ) -> None:
        self.events.append(
            TelemetryEvent(
                timestamp=_utc_now_iso(),
                category="tool_call",
                name=tool_name,
                status="ok" if ok else "error",
                duration_ms=round(duration_ms, 2),
                details={
                    "scope": scope,
                    "idempotent": idempotent,
                    "summary": redact_secrets(summary),
                },
            )
        )

    def record_approval(
        self,
        *,
        tool_name: str,
        approved: bool,
        reason: str,
        approval_id: str,
    ) -> None:
        self.events.append(
            TelemetryEvent(
                timestamp=_utc_now_iso(),
                category="approval",
                name=tool_name,
                status="approved" if approved else "denied",
                details={
                    "approval_id": approval_id,
                    "reason": redact_secrets(reason),
                },
            )
        )

    def record_memory_op(
        self,
        *,
        operation: str,
        phase: str,
        item_count: int,
    ) -> None:
        self.events.append(
            TelemetryEvent(
                timestamp=_utc_now_iso(),
                category="memory",
                name=operation,
                status="ok",
                details={"phase": phase, "item_count": item_count},
            )
        )

    def record_subagent_handoff(
        self,
        *,
        parent_agent: str,
        child_agent: str,
        context_id: str,
        memory_posture: str,
        status: str,
    ) -> None:
        self.events.append(
            TelemetryEvent(
                timestamp=_utc_now_iso(),
                category="subagent_handoff",
                name=f"{parent_agent}->{child_agent}",
                status=status,
                details={
                    "context_id": context_id,
                    "memory_posture": memory_posture,
                },
            )
        )

    def record_runtime_event(self, *, name: str, status: str, details: dict[str, Any]) -> None:
        clean_details = {k: redact_secrets(str(v)) for k, v in details.items()}
        self.events.append(
            TelemetryEvent(
                timestamp=_utc_now_iso(),
                category="runtime",
                name=name,
                status=status,
                details=clean_details,
            )
        )

    def record_sdk_friction(
        self,
        *,
        building_block: str,
        severity: str,
        observation: str,
        workaround: str,
    ) -> None:
        self.events.append(
            TelemetryEvent(
                timestamp=_utc_now_iso(),
                category="sdk_friction",
                name=building_block,
                status=severity,
                details={
                    "observation": redact_secrets(observation),
                    "workaround": redact_secrets(workaround),
                },
            )
        )

    def summary(self) -> dict[str, Any]:
        counts: dict[str, int] = {}
        for event in self.events:
            counts[event.category] = counts.get(event.category, 0) + 1
        return {
            "openminion_version": self.sdk_version,
            "total_events": len(self.events),
            "counts_by_category": counts,
            "approvals_granted": sum(
                1 for e in self.events if e.category == "approval" and e.status == "approved"
            ),
            "approvals_denied": sum(
                1 for e in self.events if e.category == "approval" and e.status == "denied"
            ),
            "tool_calls": counts.get("tool_call", 0),
            "memory_ops": counts.get("memory", 0),
            "subagent_handoffs": counts.get("subagent_handoff", 0),
            "sdk_friction_findings": counts.get("sdk_friction", 0),
        }

    def to_dossier_payload(self) -> dict[str, Any]:
        return {
            "summary": self.summary(),
            "events": [event.model_dump(mode="json") for event in self.events],
        }


"""Run-scoped OpenMinion tools and a guarded HTTP transcript."""

from __future__ import annotations

from collections.abc import Callable
from threading import Lock
from typing import Literal

from openminion import tool

from .fixtures import fetch_fixture
from .models import Decision, RunInputs, Schema, Snapshot, Step, TOOL_NAMES
from .protocol import Gate
from .verdict_client import fetch_live

REVIEW_TOOL = "record_precheck_review"
Transport = Callable[[RunInputs, Step], Snapshot]


class ToolEvent(Schema):
    name: str
    disposition: Literal["observed", "cached", "out_of_order", "accepted", "rejected"]
    status: int | None = None
    outcome: str
    reason: str
    decision: Decision | None = None


class Workflow:
    def __init__(
        self, inputs: RunInputs, transport: Transport | None = None,
        on_event: Callable[[ToolEvent], None] | None = None,
    ) -> None:
        self.gate = Gate(inputs)
        self.transport = transport or (fetch_live if inputs.source == "live" else fetch_fixture)
        self.on_event = on_event
        self.events: list[ToolEvent] = []
        self.decision: Decision | None = None
        self._lock = Lock()

    def _record(self, event: ToolEvent) -> None:
        self.events.append(event)
        if self.on_event is not None:
            self.on_event(event)

    def observe(self, step: Step) -> dict:
        with self._lock:
            snapshot = next((entry for entry in self.gate.snapshots if entry.step == step), None)
            if snapshot is not None:
                disposition = "cached"
            elif step != self.gate.next_step:
                disposition = "out_of_order"
            else:
                snapshot = self.transport(self.gate.inputs, step)
                self.gate.ingest(snapshot)
                disposition = "observed"
            report = self.gate.report
            status = snapshot.status if snapshot else None
            self._record(ToolEvent(
                name=TOOL_NAMES[step], disposition=disposition,
                status=status, outcome=report.outcome, reason=report.reason,
            ))
            response = {"outcome": report.outcome, "reason": report.reason, "http_status": status}
            if self.gate.next_step is not None:
                response["next_tool"] = TOOL_NAMES[self.gate.next_step]
            if report.challenge:
                response["differences"] = report.differences
            return response

    def review(self, decision: Decision) -> dict:
        with self._lock:
            report = self.gate.report
            accepted = self.gate.next_step is None and decision == report.outcome.upper()
            if accepted:
                self.decision = decision
            self._record(ToolEvent(
                name=REVIEW_TOOL, disposition="accepted" if accepted else "rejected",
                outcome=report.outcome, reason=report.reason, decision=decision,
            ))
            response = {"recorded": accepted, "outcome": report.outcome}
            if self.gate.next_step is not None:
                response["next_tool"] = TOOL_NAMES[self.gate.next_step]
            return response

    def tools(self) -> list[Callable]:
        @tool(min_scope="READ_ONLY", idempotent=True)
        def check_verdict_api_health() -> dict:
            """Check service health first. Use empty arguments {}."""
            return self.observe("health")

        @tool(min_scope="READ_ONLY", idempotent=True)
        def fetch_verdict_catalog() -> dict:
            """Read the saved target's price and apply the budget gate. Use {}."""
            return self.observe("catalog")

        @tool(min_scope="READ_ONLY", idempotent=True)
        def probe_verdict_challenge() -> dict:
            """Read one unpaid HTTP 402 quote and compare it with the catalog. Use {}."""
            return self.observe("challenge")

        @tool(min_scope="READ_ONLY", idempotent=True)
        def record_precheck_review(decision: Decision) -> dict:
            """Record CLEAR for a clear result or HOLD for a hold result. Then stop."""
            return self.review(decision)

        return [
            check_verdict_api_health, fetch_verdict_catalog, probe_verdict_challenge,
            record_precheck_review,
        ]

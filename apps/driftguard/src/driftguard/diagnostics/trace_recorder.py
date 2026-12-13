"""Telemetry and streaming event recorder for OpenMinion SDK runs."""

from __future__ import annotations

import time
from typing import Any, Literal

from pydantic import BaseModel, Field

from driftguard.diagnostics.secret_redactor import redact_payload, redact_text


class RunTraceSummary(BaseModel):
    """Structured telemetry summary emitted per DriftGuard audit."""

    session_id: str
    provider: str
    model: str
    mode: Literal["live", "offline"]
    duration_ms: int = Field(ge=0)
    stream_event_count: int = Field(default=0, ge=0)
    stream_event_kinds: dict[str, int] = Field(default_factory=dict)
    run_id: str | None = None
    run_state: str | None = None
    thread_id: str | None = None
    stats: dict[str, Any] = Field(default_factory=dict)
    blocks_exercised: list[str] = Field(default_factory=list)
    errors: list[str] = Field(default_factory=list)
    observations: list[str] = Field(default_factory=list)


class TraceRecorder:
    """Collect OpenMinion stream events, AgentRunResult stats, and error notes."""

    def __init__(
        self,
        session_id: str,
        provider: str,
        model: str,
        mode: Literal["live", "offline"],
    ) -> None:
        self._start_ns = time.monotonic_ns()
        self.session_id = session_id
        self.provider = provider
        self.model = model
        self.mode: Literal["live", "offline"] = mode
        self.stream_event_count = 0
        self.stream_event_kinds: dict[str, int] = {}
        self.run_id: str | None = None
        self.run_state: str | None = None
        self.thread_id: str | None = None
        self.stats: dict[str, Any] = {}
        self.blocks_exercised: list[str] = []
        self.errors: list[str] = []
        self.observations: list[str] = []

    def on_delta(self, event: object) -> None:
        """Safe callback for Agent.run_stream(..., on_delta=...)."""
        self.stream_event_count += 1
        kind = "delta"
        if isinstance(event, dict):
            kind = str(event.get("kind") or event.get("type") or "delta")
        else:
            kind = str(getattr(event, "kind", None) or getattr(event, "type", None) or type(event).__name__)
        self.stream_event_kinds[kind] = self.stream_event_kinds.get(kind, 0) + 1

    def record_result(self, result: Any) -> None:
        """Capture public AgentRunResult metadata and stats safely."""
        self.run_id = getattr(result, "run_id", None)
        self.run_state = getattr(result, "run_state", None)
        self.thread_id = getattr(result, "thread_id", None)
        raw_stats = getattr(result, "stats", None)
        if isinstance(raw_stats, dict):
            self.stats = redact_payload(raw_stats)

    def record_block(self, block_name: str) -> None:
        if block_name not in self.blocks_exercised:
            self.blocks_exercised.append(block_name)

    def record_error(self, message: str) -> None:
        self.errors.append(redact_text(message))

    def record_observation(self, note: str) -> None:
        self.observations.append(redact_text(note))

    def finalize(self) -> RunTraceSummary:
        """Finalize elapsed latency and return redacted RunTraceSummary."""
        elapsed_ms = max(0, (time.monotonic_ns() - self._start_ns) // 1_000_000)
        return RunTraceSummary(
            session_id=self.session_id,
            provider=self.provider,
            model=self.model,
            mode=self.mode,
            duration_ms=elapsed_ms,
            stream_event_count=self.stream_event_count,
            stream_event_kinds=dict(self.stream_event_kinds),
            run_id=self.run_id,
            run_state=self.run_state,
            thread_id=self.thread_id,
            stats=self.stats,
            blocks_exercised=list(self.blocks_exercised),
            errors=list(self.errors),
            observations=list(self.observations),
        )

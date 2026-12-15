from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path

from pr_conformance.trace import TurnTraceWriter


@dataclass(frozen=True)
class FakeChunk:
    trace_id: str = "trace-1"
    kind: str = "phase"
    data: dict = field(default_factory=lambda: {"phase": "model"})
    ts: str = "2026-12-15T18:00:00Z"
    schema_version: str = "openminion.turn-stream.v1"
    sequence: int = 0
    event_id: str = "evt-1"


def test_writer_records_schema_and_sequence(tmp_path: Path) -> None:
    path = tmp_path / "runs" / "trace.jsonl"
    with TurnTraceWriter(path) as writer:
        writer(FakeChunk())
        writer(FakeChunk(kind="tool_call", event_id="evt-2"))
        writer.summary(verdict="ready", score=90)
    lines = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [line["kind"] for line in lines] == ["phase", "tool_call", "run_summary"]
    assert all(line["schema_version"] == "openminion.turn-stream.v1" for line in lines[:2])
    assert [line["sequence"] for line in lines[:2]] == [1, 2]
    assert lines[2]["verdict"] == "ready"


def test_writer_accepts_plain_mappings(tmp_path: Path) -> None:
    path = tmp_path / "trace.jsonl"
    with TurnTraceWriter(path) as writer:
        writer({"kind": "delta", "data": {"text": "hi"}})
    record = json.loads(path.read_text(encoding="utf-8").strip())
    assert record["kind"] == "delta"
    assert record["sequence"] == 1


class PydanticLikeEvent:
    """Stand-in for the SDK event the runtime actually forwards."""

    def __init__(self, status_key: str) -> None:
        self._payload = {
            "schema_version": "openminion.phase-status.v1",
            "trace_id": "trace-2",
            "status_key": status_key,
            "label": "Analyzing request...",
        }

    def model_dump(self) -> dict:
        return dict(self._payload)


def test_writer_records_sdk_event_objects(tmp_path: Path) -> None:
    path = tmp_path / "trace.jsonl"
    with TurnTraceWriter(path) as writer:
        writer(PydanticLikeEvent("analyzing"))
        writer(PydanticLikeEvent("executing"))
    records = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    assert [record["status_key"] for record in records] == ["analyzing", "executing"]
    assert records[0]["schema_version"] == "openminion.phase-status.v1"
    assert [record["sequence"] for record in records] == [1, 2]

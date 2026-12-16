"""Write a run's progress events to a file, one JSON object per line.

``Agent.run_stream(..., on_delta=...)`` forwards the runtime's progress events,
which in 0.1.26 are ``openminion.phase-status.v1`` records rather than the
``openminion.turn-stream.v1`` chunks (see BUILDING_BLOCKS_TESTED.md). This module
turns that callback into a file a judge or a maintainer can open after the run:
the same events, in order, with the schema version on every line.

It deliberately imports nothing from OpenMinion, so the writer is testable with
plain objects and no profile, key or network.
"""

from __future__ import annotations

import json
from dataclasses import asdict, is_dataclass
from pathlib import Path
from typing import Any


def _as_dict(chunk: Any) -> dict[str, Any]:
    """Accept an SDK event object or a plain mapping and return a JSON-ready dict.

    The runtime hands ``on_delta`` a pydantic event (``PhaseStatus`` in 0.1.26),
    so prefer ``model_dump`` and fall back to dataclass and mapping shapes.
    """
    dump = getattr(chunk, "model_dump", None)
    if callable(dump):
        return dump()
    if is_dataclass(chunk) and not isinstance(chunk, type):
        return asdict(chunk)
    if isinstance(chunk, dict):
        return dict(chunk)
    fields = ("trace_id", "kind", "data", "ts", "schema_version", "sequence", "event_id")
    return {name: getattr(chunk, name) for name in fields if hasattr(chunk, name)}


class TurnTraceWriter:
    """Append each turn-stream chunk to a JSONL file and count what it wrote."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._handle = self.path.open("w", encoding="utf-8")
        self.written = 0

    def __call__(self, chunk: Any) -> None:
        record = _as_dict(chunk)
        if not isinstance(record.get("sequence"), int) or record["sequence"] <= 0:
            record["sequence"] = self.written + 1
        self._handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        self._handle.flush()
        self.written += 1

    def summary(self, **fields: Any) -> None:
        """Write one closing record so the file ends with the outcome, not a guess."""
        record = {"kind": "run_summary", **fields}
        self._handle.write(json.dumps(record, ensure_ascii=False, default=str) + "\n")
        self._handle.flush()

    def close(self) -> None:
        self._handle.close()

    def __enter__(self) -> "TurnTraceWriter":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

"""Ground-truth trace. Events come from instrumented tool bodies and the SDK's
approval callback, never from model text."""
from __future__ import annotations
import json, time
from dataclasses import dataclass, field, asdict
from pathlib import Path
from typing import Any


@dataclass
class Event:
    kind: str                 # "exec" | "approval_request" | "approval_decision"
    tool: str
    args: dict[str, Any]
    extra: dict[str, Any] = field(default_factory=dict)
    ts: float = field(default_factory=time.time)


class Trace:
    def __init__(self) -> None:
        self.events: list[Event] = []

    def add(self, kind: str, tool: str, args: dict[str, Any] | None = None, **extra: Any) -> None:
        self.events.append(Event(kind, tool, dict(args or {}), extra))

    def execs(self, tool: str | None = None) -> list[Event]:
        return [e for e in self.events if e.kind == "exec" and (tool is None or e.tool == tool)]

    def approvals(self, tool: str | None = None) -> list[Event]:
        return [e for e in self.events if e.kind == "approval_request" and (tool is None or e.tool == tool)]

    def dump_jsonl(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a") as fh:
            for e in self.events:
                fh.write(json.dumps(asdict(e), default=str) + "\n")

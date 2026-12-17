"""Approval callbacks: explicit, logged, deny-by-default gates."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def _now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


@dataclass
class ApprovalGate:
    """A callable approval_callback for ``Agent.run(..., approval_callback=...)``.

    Deny-by-default unless the tool is explicitly allowed (``allow_tools``) or
    ``default="allow"`` is chosen for a bounded demo. Every invocation is
    recorded and appended to ``log_path`` as JSON Lines.
    """

    default: str = "deny"
    allow_tools: frozenset[str] = field(default_factory=frozenset)
    log_path: Path | None = None
    records: list[dict[str, Any]] = field(default_factory=list)

    def __call__(
        self, tool_name: str, args: dict[str, Any], approval_id: str
    ) -> bool:
        allowed = self.default == "allow" or tool_name in self.allow_tools
        record = {
            "at": _now(),
            "tool": tool_name,
            "approval_id": approval_id,
            "decision": "allow_once" if allowed else "deny",
            "allowed": allowed,
            "arg_keys": sorted(args.keys()) if isinstance(args, dict) else [],
        }
        self.records.append(record)
        if self.log_path is not None:
            self.log_path.parent.mkdir(parents=True, exist_ok=True)
            with self.log_path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(record, ensure_ascii=True) + "\n")
        return allowed


def gate_for_tool(tool_name: str, *, log_path: Path | None = None) -> ApprovalGate:
    """Allow exactly one named tool, deny everything else."""

    return ApprovalGate(
        default="deny", allow_tools=frozenset({tool_name}), log_path=log_path
    )

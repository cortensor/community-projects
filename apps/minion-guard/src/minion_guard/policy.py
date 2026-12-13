"""Human-approval policy gate and decision audit log for OpenMinion ActionPolicy turns."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
import json
from typing import Any, Callable


def _sanitize_args(args: dict[str, Any]) -> dict[str, Any]:
    """Truncate large payloads and mask secret-like fields in approval audit records."""
    sanitized: dict[str, Any] = {}
    for key, value in args.items():
        low = key.lower()
        if any(tok in low for tok in ("key", "token", "secret", "password", "auth")):
            sanitized[key] = "<REDACTED>"
            continue
        rendered = value if isinstance(value, str) else json.dumps(value, default=str)
        sanitized[key] = rendered if len(rendered) <= 180 else f"{rendered[:177]}..."
    return sanitized


@dataclass(frozen=True)
class ApprovalRecord:
    """Single audited ActionPolicy approval decision recorded during an Agent turn."""

    timestamp_utc: str
    approval_id: str
    tool_name: str
    approved: bool
    mode: str
    reason: str
    args_preview: dict[str, Any]


@dataclass
class ApprovalGate:
    """Implements OpenMinion's ``approval_callback(tool_name, args, approval_id)`` hook."""

    mode: str = "interactive"  # "approve_writes" | "deny_writes" | "interactive"
    prompt_fn: Callable[[str], str] = input
    records: list[ApprovalRecord] = field(default_factory=list)

    def __call__(self, tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        if self.mode not in {"approve_writes", "deny_writes", "interactive"}:
            raise ValueError(f"Unknown ApprovalGate mode: {self.mode!r}")

        preview = _sanitize_args(args)
        if self.mode == "approve_writes":
            approved, reason = True, "explicit --approve-writes policy"
        elif self.mode == "deny_writes":
            approved, reason = False, "explicit --deny-writes policy"
        else:
            print(f"\n[ApprovalGate] Tool={tool_name} approval_id={approval_id}")
            print(f"[ApprovalGate] Args preview: {json.dumps(preview, ensure_ascii=True)}")
            answer = self.prompt_fn("Approve side-effecting tool execution? [y/N]: ").strip().lower()
            approved = answer in {"y", "yes"}
            reason = "operator approved interactively" if approved else "operator declined interactively"

        self.records.append(
            ApprovalRecord(
                timestamp_utc=datetime.now(timezone.utc).isoformat(),
                approval_id=approval_id,
                tool_name=tool_name,
                approved=approved,
                mode=self.mode,
                reason=reason,
                args_preview=preview,
            )
        )
        return approved

    def summary(self) -> dict[str, object]:
        """Serialize approval decision history."""
        return {
            "mode": self.mode,
            "total_requests": len(self.records),
            "approved_count": sum(1 for r in self.records if r.approved),
            "denied_count": sum(1 for r in self.records if not r.approved),
            "records": [asdict(r) for r in self.records],
        }

"""Human-in-the-loop approval callbacks for OpenMinion action policy gates."""

from __future__ import annotations

from typing import Any, Callable, Literal
from pydantic import BaseModel, Field

ApprovalMode = Literal["pause", "allow_once", "deny"]


class ApprovalDecisionRecord(BaseModel):
    """Audit entry for a single approval callback evaluation."""

    tool_name: str
    approval_id: str
    allowed: bool
    reason: str


class ApprovalAuditLog(BaseModel):
    """Records every policy approval decision made during a run."""

    entries: list[ApprovalDecisionRecord] = Field(default_factory=list)

    def record(self, tool_name: str, approval_id: str, allowed: bool, reason: str) -> None:
        self.entries.append(
            ApprovalDecisionRecord(
                tool_name=tool_name,
                approval_id=approval_id,
                allowed=allowed,
                reason=reason,
            )
        )


def build_approval_callback(
    mode: ApprovalMode,
    allowed_tools: set[str],
    audit_log: ApprovalAuditLog,
) -> Callable[[str, dict[str, Any], str], bool] | None:
    """Return an OpenMinion approval_callback for deny/allow_once, or None for pause."""
    if mode == "pause":
        return None

    consumed_tools: set[str] = set()

    def decide(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        del args
        if mode == "deny":
            audit_log.record(tool_name, approval_id, False, "Denied by operator policy mode=deny.")
            return False

        if tool_name not in allowed_tools:
            audit_log.record(tool_name, approval_id, False, f"Unrequested tool {tool_name} denied.")
            return False

        if tool_name in consumed_tools:
            audit_log.record(tool_name, approval_id, False, "Single-use allowance already consumed.")
            return False

        consumed_tools.add(tool_name)
        audit_log.record(tool_name, approval_id, True, "Approved once by operator allowance.")
        return True

    return decide

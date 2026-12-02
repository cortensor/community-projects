"""Fail-closed single-use approval gate for OpenMinion action_policy confirmations."""

from __future__ import annotations

from typing import Any

from .models import ApprovalDecisionRecord

WRITE_ARTIFACTS_TOOL = "write_audit_artifacts"
DESTRUCTIVE_PATCH_TOOL = "write_remediation_patch"


class SolAuditApprovalGate:
    """Fail-closed single-use OpenMinion approval_callback with full audit logging.

    Policy invariants enforced:
    1. Unknown tools are denied fail-closed.
    2. Destructive source-patching (`write_remediation_patch`) is denied by default
       unless `allow_destructive=True` is explicitly opted in.
    3. `write_audit_artifacts` is denied when `allow_artifact_write=False`, and when
       `allow_artifact_write=True` its allowance is strictly single-use (any replay
       or duplicate write attempt in the same run is denied).
    """

    def __init__(
        self,
        *,
        allow_artifact_write: bool = False,
        allow_destructive: bool = False,
        allowed_tools: tuple[str, ...] = (WRITE_ARTIFACTS_TOOL,),
    ) -> None:
        self.allow_artifact_write = allow_artifact_write
        self.allow_destructive = allow_destructive
        self.allowed_tools = set(allowed_tools)
        self._consumed_writes = 0
        self.records: list[ApprovalDecisionRecord] = []

    def __call__(self, tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        normalized = str(tool_name or "").strip()
        base_name = normalized.split(".")[0] if normalized.endswith(".default") else normalized
        arg_keys = sorted(str(k) for k in (args or {}).keys())

        if base_name == DESTRUCTIVE_PATCH_TOOL:
            if not self.allow_destructive:
                self.records.append(
                    ApprovalDecisionRecord(
                        approval_id=approval_id,
                        tool_name=base_name,
                        decision="DENY",
                        reason="denied:destructive_source_mutation_blocked_by_default",
                        args_keys=arg_keys,
                    )
                )
                return False
            self.records.append(
                ApprovalDecisionRecord(
                    approval_id=approval_id,
                    tool_name=base_name,
                    decision="ALLOW_ONCE",
                    reason="allowed_once:explicit_destructive_opt_in",
                    args_keys=arg_keys,
                )
            )
            self.allow_destructive = False
            return True

        if base_name not in self.allowed_tools:
            self.records.append(
                ApprovalDecisionRecord(
                    approval_id=approval_id,
                    tool_name=base_name or "unknown",
                    decision="DENY",
                    reason=f"denied:fail_closed_unrecognized_tool:{base_name}",
                    args_keys=arg_keys,
                )
            )
            return False

        if not self.allow_artifact_write:
            self.records.append(
                ApprovalDecisionRecord(
                    approval_id=approval_id,
                    tool_name=base_name,
                    decision="DENY",
                    reason="denied:artifact_write_not_approved",
                    args_keys=arg_keys,
                )
            )
            return False

        if self._consumed_writes >= 1:
            self.records.append(
                ApprovalDecisionRecord(
                    approval_id=approval_id,
                    tool_name=base_name,
                    decision="DENY",
                    reason="denied:single_use_write_allowance_already_consumed",
                    args_keys=arg_keys,
                )
            )
            return False

        self._consumed_writes += 1
        self.records.append(
            ApprovalDecisionRecord(
                approval_id=approval_id,
                tool_name=base_name,
                decision="ALLOW_ONCE",
                reason="allowed_once:artifact_report_write_approved",
                args_keys=arg_keys,
            )
        )
        return True

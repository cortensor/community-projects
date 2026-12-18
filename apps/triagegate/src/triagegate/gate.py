from collections.abc import Callable

from .audit import AuditLog
from .models import GateDecision, IssueTriage, Policy
from .policy import evaluate


def make_gate(
    policy: Policy, classification: dict[str, IssueTriage], audit: AuditLog,
    approve_close: bool,
) -> Callable[[str, dict, str], bool]:
    def gate(tool_name: str, args: dict, approval_id: str) -> bool:
        try:
            issue_id = args.get("issue_id")
            triage = classification.get(issue_id) if isinstance(issue_id, str) else None
            decision = evaluate(tool_name, args, triage, policy, approve_close)
            audit.append(tool_name, args, approval_id, decision)
            return decision.decision == "allow"
        except Exception:
            try:
                audit.append(
                    tool_name, args, approval_id,
                    GateDecision(
                        decision="deny", policy_rule="gate_error",
                        reason="The gate encountered an internal error.",
                    ),
                )
            except Exception:
                # An unavailable audit sink must never turn a failure into approval.
                pass
            return False

    return gate

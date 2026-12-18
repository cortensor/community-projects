from pathlib import Path

from .models import GateDecision, IssueTriage, Policy


def load_policy(path) -> Policy:
    return Policy.model_validate_json(Path(path).read_bytes())


def evaluate(
    tool_name: str, args: dict, triage: IssueTriage | None, policy: Policy,
    approve_close: bool,
) -> GateDecision:
    if policy.deny_writes_on_security and triage is not None and triage.is_security():
        return GateDecision(
            decision="deny", policy_rule="security_issue_write_denied",
            reason="Policy denies writes on security issues.",
        )

    if triage is None:
        return GateDecision(
            decision="deny", policy_rule="unknown_issue",
            reason="The issue has no classification.",
        )

    if tool_name == "apply_labels" or tool_name.endswith((".apply_labels", "_apply_labels")):
        labels = args.get("labels")
        if isinstance(labels, list) and all(
            isinstance(label, str) and label in policy.allowed_labels for label in labels
        ):
            return GateDecision(
                decision="allow", policy_rule="label_allowlist",
                reason="All requested labels are on the allowlist.",
            )
        return GateDecision(
            decision="deny", policy_rule="label_not_allowed",
            reason="The request must contain a list of allowed labels.",
        )

    if tool_name == "close_issue" or tool_name.endswith((".close_issue", "_close_issue")):
        if policy.close_requires_flag and not approve_close:
            return GateDecision(
                decision="deny", policy_rule="close_requires_flag",
                reason="Closing issues requires the approval flag.",
            )
        if triage.category not in policy.close_allowed_categories:
            return GateDecision(
                decision="deny", policy_rule="close_only_spam",
                reason="Policy does not allow closing issues in this category.",
            )
        return GateDecision(
            decision="allow", policy_rule="close_allowed",
            reason="Policy allows closing this issue.",
        )

    return GateDecision(
        decision="deny", policy_rule="unknown_tool",
        reason="The tool has no write policy.",
    )

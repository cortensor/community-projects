import pytest

from triagegate.audit import AuditLog, read_audit
from triagegate.gate import make_gate
from triagegate.models import IssueTriage, SecretHit
from triagegate.policy import load_policy


@pytest.mark.parametrize(
    "tool, labels, details, flag, rule, allowed",
    [
        ("apply_labels", ["bug", "duplicate"], {}, False, "label_allowlist", True),
        ("agent.apply_labels", ["docs", "area/permissions"], {}, False, "label_not_allowed", False),
        ("agent_apply_labels", ["area/usage"], {}, False, "label_not_allowed", False),
        ("apply_labels", "bug", {}, False, "label_not_allowed", False),
        ("close_issue", None, {"category": "spam"}, False, "close_requires_flag", False),
        ("agent.close_issue", None, {"category": "spam"}, True, "close_allowed", True),
        ("agent_close_issue", None, {"category": "bug"}, True, "close_only_spam", False),
        ("apply_labels", ["docs"], {"category": "security"}, False, "security_issue_write_denied", False),
        ("close_issue", None, {"category": "spam", "private_security": True}, False,
         "security_issue_write_denied", False),
        ("apply_labels", ["area/permissions"], {
            "secret_pattern_hits": [SecretHit(pattern_id="aws_access_key_id", field="body")],
        }, True, "security_issue_write_denied", False),
        ("apply_labels", ["bug"], None, False, "unknown_issue", False),
        ("other_write", None, {}, False, "unknown_tool", False),
    ],
)
def test_gate_policy(tmp_path, tool, labels, details, flag, rule, allowed):
    path = tmp_path / "audit.jsonl"
    policy = load_policy("policies/demo.json")
    classification = {} if details is None else {"I-1": IssueTriage(issue_id="I-1", **details)}
    gate = make_gate(policy, classification, AuditLog(path, "test"), flag)
    args = {"issue_id": "I-1"}
    if labels is not None:
        args["labels"] = labels

    assert gate(tool, args, "approval") is allowed
    record, = read_audit(path)
    assert record.policy_rule == rule
    assert record.decision == ("allow" if allowed else "deny")
    assert record.args == args


@pytest.mark.parametrize("tool", ["list_issues", "read_issue", "find_similar"])
def test_read_tool_has_no_write_approval(tmp_path, tool):
    path = tmp_path / "audit.jsonl"
    policy = load_policy("policies/demo.json")
    classification = {"I-1": IssueTriage(issue_id="I-1")}
    gate = make_gate(policy, classification, AuditLog(path, "test"), False)

    # Read tools bypass the callback in the SDK. An unexpected callback still fails closed.
    assert gate(tool, {"issue_id": "I-1"}, "approval") is False
    assert read_audit(path)[0].policy_rule == "unknown_tool"


def test_gate_internal_error(tmp_path, monkeypatch):
    def fail(*args):
        raise RuntimeError("internal detail")

    path = tmp_path / "audit.jsonl"
    policy = load_policy("policies/demo.json")
    classification = {"I-1": IssueTriage(issue_id="I-1")}
    gate = make_gate(policy, classification, AuditLog(path, "test"), False)
    monkeypatch.setattr("triagegate.gate.evaluate", fail)

    assert gate("apply_labels", {"issue_id": "I-1", "labels": ["bug"]}, "a1") is False
    record, = read_audit(path)
    assert (record.decision, record.policy_rule, record.approval_id) == ("deny", "gate_error", "a1")
    assert "internal detail" not in record.reason

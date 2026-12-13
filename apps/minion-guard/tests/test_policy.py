"""Unit tests for ApprovalGate sanitization and modes."""

from __future__ import annotations

import json
import pytest

from minion_guard.policy import ApprovalGate


def test_approval_gate_approve_writes_records_redacted_args() -> None:
    gate = ApprovalGate(mode="approve_writes")
    allowed = gate("write_audit_report", {"filename": "r.md", "api_key": "secret_value"}, "appr_1")
    assert allowed is True
    assert gate.summary()["approved_count"] == 1
    assert "secret_value" not in json.dumps(gate.summary())


def test_approval_gate_deny_writes_blocks_execution() -> None:
    gate = ApprovalGate(mode="deny_writes")
    allowed = gate("write_audit_report", {"filename": "r.md"}, "appr_2")
    assert allowed is False
    assert gate.summary()["denied_count"] == 1


def test_approval_gate_interactive_prompts_operator() -> None:
    answers = iter(["n", "yes"])
    gate = ApprovalGate(mode="interactive", prompt_fn=lambda _msg: next(answers))
    assert gate("write_audit_report", {"filename": "a.md"}, "appr_3") is False
    assert gate("write_audit_report", {"filename": "b.md"}, "appr_4") is True
    assert gate.summary()["total_requests"] == 2


def test_approval_gate_rejects_invalid_mode() -> None:
    gate = ApprovalGate(mode="bogus")
    with pytest.raises(ValueError, match="Unknown ApprovalGate mode"):
        gate("write_audit_report", {}, "appr_x")

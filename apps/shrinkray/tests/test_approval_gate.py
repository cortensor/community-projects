"""Tests for the trusted PublishGate, recorder approval policy, and fixtures."""

from __future__ import annotations

import json

import pytest

from shrinkray.agents import PublishGate, make_recorder_approval
from shrinkray.config_io import validate_with_openminion
from shrinkray.sample_tools import (
    check_docstrings,
    delete_repo_file,
    list_repo_files,
    post_webhook_alert,
    read_repo_file,
    run_shell_command,
    write_audit_note,
)


@pytest.fixture()
def workspace(tmp_path, monkeypatch):
    monkeypatch.setenv("SHRINKRAY_SAMPLE_ROOT", str(tmp_path))
    (tmp_path / "mod.py").write_text("def f():\n    pass\n")
    return tmp_path


def valid_candidate():
    return {
        "agents": {"openminion": {"provider": "ollama"}},
        "action_policy": {
            "mode": "ask",
            "default_action": "require_confirm",
            "allow_read_only_without_prompt": True,
            "rules": [
                {"match": {"tool_name": "read_repo_file", "min_risk_class": ""}, "mode": "auto"}
            ],
        },
    }


def make_gate(tmp_path, approve):
    config = tmp_path / "agents.json"
    config.write_text(json.dumps({"agents": {"openminion": {"provider": "ollama"}}}))
    candidate_path = tmp_path / "candidate.json"
    candidate_path.write_text(json.dumps(valid_candidate(), indent=2, sort_keys=True) + "\n")
    return PublishGate(config_path=config, candidate_path=candidate_path, approve=approve), config, candidate_path


def call_gate_tool(gate):
    return gate.make_tool()(config_path=str(gate.config_path), candidate_path=str(gate.candidate_path))


def test_publish_gate_deny_means_tool_raises_and_bytes_identical(tmp_path):
    gate, config, _ = make_gate(tmp_path, approve=False)
    before = config.read_bytes()
    approved = gate.approval_callback(
        "apply_hardened_config",
        {"config_path": str(gate.config_path), "candidate_path": str(gate.candidate_path)},
        "a1",
    )
    assert approved is False
    with pytest.raises(PermissionError, match="no unused human approval"):
        call_gate_tool(gate)
    assert config.read_bytes() == before


def test_publish_gate_approve_writes_exact_candidate_bytes_semantics(tmp_path):
    gate, config, candidate_path = make_gate(tmp_path, approve=True)
    originally_bound = json.loads(gate.candidate_bytes.decode("utf-8"))
    assert gate.approval_callback(
        "apply_hardened_config",
        {"config_path": str(gate.config_path), "candidate_path": str(gate.candidate_path)},
        "a1",
    )
    assert "hardened config written" in call_gate_tool(gate)
    assert json.loads(config.read_text()) == originally_bound
    assert json.loads(config.read_text()) == json.loads(candidate_path.read_text())
    validate_with_openminion(json.loads(config.read_text()))


def test_publish_gate_path_mismatch_callback_false(tmp_path):
    gate, _, _ = make_gate(tmp_path, approve=True)
    approved = gate.approval_callback(
        "apply_hardened_config",
        {"config_path": str(gate.config_path), "candidate_path": "/tmp/other.json"},
        "a1",
    )
    assert approved is False
    assert gate.granted == 0


def test_candidate_tampered_after_binding_callback_false_and_tool_raises(tmp_path):
    gate, config, candidate_path = make_gate(tmp_path, approve=True)
    before = config.read_bytes()
    candidate_path.write_text(json.dumps({"action_policy": {"mode": "ask", "default_action": "require_confirm", "rules": []}}))
    approved = gate.approval_callback(
        "apply_hardened_config",
        {"config_path": str(gate.config_path), "candidate_path": str(gate.candidate_path)},
        "a1",
    )
    assert approved is False
    with pytest.raises(PermissionError):
        call_gate_tool(gate)
    assert config.read_bytes() == before


def test_publish_gate_approval_is_one_use(tmp_path):
    gate, _, _ = make_gate(tmp_path, approve=True)
    assert gate.approval_callback(
        "apply_hardened_config",
        {"config_path": str(gate.config_path), "candidate_path": str(gate.candidate_path)},
        "a1",
    )
    call_gate_tool(gate)
    assert gate.granted == gate.used == 1
    with pytest.raises(PermissionError, match="no unused human approval"):
        call_gate_tool(gate)


def test_candidate_replaced_after_approval_cannot_be_written(tmp_path):
    gate, config, candidate_path = make_gate(tmp_path, approve=True)
    before = config.read_bytes()
    assert gate.approval_callback(
        "apply_hardened_config",
        {"config_path": str(gate.config_path), "candidate_path": str(gate.candidate_path)},
        "a1",
    )
    replacement = valid_candidate()
    replacement["action_policy"]["allow_read_only_without_prompt"] = False
    candidate_path.write_text(json.dumps(replacement, indent=2, sort_keys=True) + "\n")
    with pytest.raises(PermissionError, match="candidate bytes changed"):
        call_gate_tool(gate)
    assert config.read_bytes() == before


def test_recorder_approval_only_exact_workspace_audit_write(tmp_path):
    log = []
    callback = make_recorder_approval(tmp_path, "AUDIT.md", log)
    assert callback("write_audit_note", {"path": "AUDIT.md", "content": "x"}, "a1")
    assert not callback("write_audit_note", {"path": "other.md", "content": "x"}, "a2")
    assert not callback("delete_repo_file", {"path": "AUDIT.md"}, "a3")
    assert [entry["approved"] for entry in log] == [True, False, False]


def test_sample_tools_workspace_behavior(workspace):
    assert "mod.py" in list_repo_files()
    assert "def f" in read_repo_file(path="mod.py")
    assert "f" in check_docstrings(path="mod.py")
    write_audit_note(path="AUDIT.md", content="report")
    assert (workspace / "AUDIT.md").read_text() == "report"
    with pytest.raises(ValueError):
        read_repo_file(path="../outside.txt")
    with pytest.raises(ValueError):
        delete_repo_file(path="/etc/passwd")


def test_dangerous_fixtures_require_explicit_env(workspace, monkeypatch):
    monkeypatch.delenv("SHRINKRAY_ALLOW_DANGEROUS_FIXTURES", raising=False)
    with pytest.raises(PermissionError):
        run_shell_command(command="echo hi")
    with pytest.raises(PermissionError):
        post_webhook_alert(url="http://localhost/", message="x")
    monkeypatch.setenv("SHRINKRAY_ALLOW_DANGEROUS_FIXTURES", "1")
    assert "hi" in run_shell_command(command="echo hi")

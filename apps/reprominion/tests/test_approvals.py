from __future__ import annotations

import json

from reprominion.approvals import ApprovalGate, gate_for_tool


def test_default_deny_records_invocation(tmp_path):
    log_path = tmp_path / "approval.jsonl"
    gate = ApprovalGate(log_path=log_path)
    assert gate("publish_comment", {"repo": "a/b", "body": "hi"}, "cid-1") is False
    assert gate.records[0]["decision"] == "deny"
    assert gate.records[0]["tool"] == "publish_comment"
    assert gate.records[0]["arg_keys"] == ["body", "repo"]
    lines = log_path.read_text(encoding="utf-8").strip().splitlines()
    assert json.loads(lines[0])["approval_id"] == "cid-1"


def test_allow_tools_only_allows_named_tool(tmp_path):
    gate = ApprovalGate(
        default="deny",
        allow_tools=frozenset({"memory.write"}),
        log_path=tmp_path / "approval.jsonl",
    )
    assert gate("memory.write", {}, "a1") is True
    assert gate("publish_comment", {}, "a2") is False
    assert [r["allowed"] for r in gate.records] == [True, False]


def test_default_allow_for_demo():
    gate = ApprovalGate(default="allow")
    assert gate("publish_comment", {}, "x") is True


def test_gate_for_tool_helper(tmp_path):
    gate = gate_for_tool("run_repro_script", log_path=tmp_path / "g.jsonl")
    assert gate("run_repro_script", {}, "1") is True
    assert gate("other", {}, "2") is False
    assert gate.allow_tools == frozenset({"run_repro_script"})

"""Tests for policy.db reading, logical invocations, and trace correlation."""

from __future__ import annotations

from shrinkray.trace import (
    aggregate_observations,
    build_invocations,
    read_policy_db,
    read_trace_jsonl,
)
from shrinkray.tracing import TraceWriter
from shrinkray.sample_tools import list_repo_files_impl
from openminion.modules.tool.plugin_api import stable_invocation_hash
from tests.helpers import invocation, make_policy_db, record


def test_read_policy_db_matches_rewritten_session_prefix(tmp_path):
    db = tmp_path / "policy.db"
    sid = "shrinkray-rec-38b80713"
    make_policy_db(
        db,
        [
            {"tool": "a_tool", "session_id": f"{sid}::conv:{sid}:17bf", "invocation_id": "i1"},
            {"tool": "other_tool", "session_id": "other::conv:other:aa", "invocation_id": "i2"},
        ],
    )
    rows = read_policy_db(db, session_id=sid)
    assert [row.tool for row in rows] == ["a_tool"]


def test_read_policy_db_returns_empty_for_missing_file(tmp_path):
    assert read_policy_db(tmp_path / "nope.db") == []


def test_build_invocations_dedupes_approval_pair_and_preserves_order():
    records = [
        record("read_repo_file", invocation_id="i1", created_at="2026-01-01T00:00:00Z"),
        record("write_audit_note", invocation_id="i2", decision="require_confirm", risk_class="write", created_at="2026-01-01T00:00:01Z"),
        record("write_audit_note", invocation_id="i2", decision="allow", risk_class="write", created_at="2026-01-01T00:00:02Z"),
        record("check_docstrings", invocation_id="i3", created_at="2026-01-01T00:00:03Z"),
    ]
    invocations = build_invocations(records, [])
    assert [item.invocation_id for item in invocations] == ["i1", "i2", "i3"]
    write = invocations[1]
    assert write.decisions == ["require_confirm", "allow"]
    assert write.final_decision == "allow"


def test_fifo_hash_correlation_duplicate_hashes_and_unmatched():
    records = [
        record("read_repo_file", invocation_id="i1", invocation_hash="same", created_at="2026-01-01T00:00:00Z"),
        record("read_repo_file", invocation_id="i2", invocation_hash="same", created_at="2026-01-01T00:00:01Z"),
        record("read_repo_file", invocation_id="i3", invocation_hash="missing", created_at="2026-01-01T00:00:02Z"),
    ]
    rows = [
        {"tool": "read_repo_file", "method": "default", "invocation_hashes": ["same"], "args": {"path": "a.py"}, "ts": 1, "session_id": "s1"},
        {"tool": "read_repo_file", "method": "default", "invocation_hashes": ["same"], "args": {"path": "b.py"}, "ts": 2, "session_id": "s1"},
    ]
    invocations = build_invocations(records, rows, session_id="s1")
    assert [item.args for item in invocations] == [{"path": "a.py"}, {"path": "b.py"}, None]
    assert [item.args_matched for item in invocations] == [True, True, False]


def test_defaults_stripped_hash_matches_db_row_hashed_with_empty_args(tmp_path):
    writer = TraceWriter(tmp_path / "trace.jsonl", session_id="s1")
    writer.record(tool_name="list_repo_files", args={"root": ""}, impl=list_repo_files_impl)
    rows = read_trace_jsonl(tmp_path / "trace.jsonl")
    empty_hash = stable_invocation_hash(tool="list_repo_files", method="default", args={})
    assert empty_hash in rows[0]["invocation_hashes"]
    records = [record("list_repo_files", invocation_id="i1", invocation_hash=empty_hash)]
    invocations = build_invocations(records, rows, session_id="s1")
    assert invocations[0].args_matched
    assert invocations[0].args == {"root": ""}


def test_aggregate_uses_highest_risk_severity():
    low = invocation("tool_a", risk_class="read", invocation_id="i1")
    high = invocation("tool_a", risk_class="write", invocation_id="i2")
    high.risk_spec = {"risk_class": "write", "side_effects": "local"}
    obs = aggregate_observations([low, high])[0]
    assert obs.count == 2
    assert obs.risk_class == "write"
    assert obs.risk_spec["side_effects"] == "local"


def test_empty_risk_class_default_is_empty_string():
    item = invocation("tool_a", risk_class="read")
    item.risk_spec = {}
    obs = aggregate_observations([item])[0]
    assert obs.risk_class == ""

"""Integration tests for OpenMinion 0.1 READ_ONLY tools, WRITE_SAFE ActionPolicy gate, and durable state."""

from __future__ import annotations

from pathlib import Path

from minionprobe.agent import (
    build_default_patch_proposal,
    run_agent_diagnosis,
    run_guarded_patch,
)
from minionprobe.inspector import inspect_openminion_project, inspect_project_databases
from minionprobe.runtime import JsonlTraceWriter, ManagedProbeRuntime


def test_read_only_diagnosis_runs_without_approval_and_returns_structured_output(
    mock_probe_runtime: ManagedProbeRuntime,
    broken_project_copy: Path,
    tmp_path: Path,
) -> None:
    trace_file = tmp_path / "diag_trace.jsonl"
    trace = JsonlTraceWriter(trace_file)

    static_report, agent_output, turn_meta = run_agent_diagnosis(
        managed=mock_probe_runtime,
        target_project=broken_project_copy,
        trace=trace,
    )

    assert static_report.overall_status == "broken"
    assert agent_output.status == "broken"
    assert not turn_meta["validation_fallback"]
    assert set(agent_output.top_issues) == {
        "HARDCODED_API_KEY",
        "GATEWAY_TIMEOUT_TOO_LOW",
        "RUNTIME_DEMO_MODE_MISMATCH",
        "ACTION_POLICY_INVALID_MODE",
    }
    assert "inspect_project_config" in turn_meta["tools_invoked"]
    assert "inspect_sqlite_databases" in turn_meta["tools_invoked"]
    assert turn_meta["run_id"]
    assert turn_meta["session_id"]
    assert trace_file.is_file()
    assert len(trace.events) >= 2


def test_write_safe_rejected_is_safe_noop(
    mock_probe_runtime: ManagedProbeRuntime,
    broken_project_copy: Path,
    tmp_path: Path,
) -> None:
    report = inspect_openminion_project(broken_project_copy)
    proposal = build_default_patch_proposal(report)
    assert proposal is not None

    cfg_path = Path(proposal.target_path)
    before_bytes = cfg_path.read_bytes()
    trace = JsonlTraceWriter(tmp_path / "reject_trace.jsonl")

    result = run_guarded_patch(
        managed=mock_probe_runtime,
        proposal=proposal,
        approval_handler=lambda _t, _a, _id: False,
        trace=trace,
    )

    assert result.approval_requested is True
    assert result.approved is False
    assert result.applied is False
    assert cfg_path.read_bytes() == before_bytes
    assert not list(cfg_path.parent.glob("agents.json.*.bak"))


def test_write_safe_approved_patches_and_heals_project(
    mock_probe_runtime: ManagedProbeRuntime,
    broken_project_copy: Path,
    tmp_path: Path,
) -> None:
    report_before = inspect_openminion_project(broken_project_copy)
    proposal = build_default_patch_proposal(report_before)
    assert proposal is not None

    trace = JsonlTraceWriter(tmp_path / "approve_trace.jsonl")

    result = run_guarded_patch(
        managed=mock_probe_runtime,
        proposal=proposal,
        approval_handler=lambda _t, _a, _id: True,
        trace=trace,
    )

    assert result.approval_requested is True
    assert result.approved is True
    assert result.applied is True
    assert result.verified
    assert Path(result.backup_path).is_file()
    assert Path(result.backup_path).stat().st_mode & 0o077 == 0

    report_after = inspect_openminion_project(broken_project_copy)
    assert report_after.overall_status == "healthy"
    assert report_after.config_valid is True
    assert report_after.action_policy_mode == "ask"


def test_openminion_runtime_creates_healthy_sqlite_databases(
    mock_probe_runtime: ManagedProbeRuntime,
) -> None:
    dbs = inspect_project_databases(mock_probe_runtime.home_root)
    names = {db.name for db in dbs}
    assert "state/openminion.db" in names
    assert "policy/policy.db" in names
    assert all(db.integrity_ok or db.skipped for db in dbs)

    posture = mock_probe_runtime.runtime.runtime_posture()
    assert isinstance(posture, dict)
    assert posture

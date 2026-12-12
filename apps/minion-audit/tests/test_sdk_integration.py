"""Integration tests exercising OpenMinion 0.1.26 SDK surfaces offline (zero API keys)."""

from __future__ import annotations

import json
from pathlib import Path

from openminion import MemoryBundle

from minion_audit.agent_runner import (
    extract_schema_valid_json,
    render_markdown_report,
    run_openminion_audit,
)
from minion_audit.configs import write_portable_config
from minion_audit.models import AuditVerdict, RemediationAction
from minion_audit.scanner import scan_repository
from minion_audit.tools import build_audit_tools

SAMPLE_REPO = Path(__file__).resolve().parents[1] / "examples" / "sample_agent_repo"


def test_audit_tools_enforce_workspace_boundary_and_redaction(tmp_path: Path) -> None:
    report_dest = tmp_path / "out" / "audit.md"
    tools, state = build_audit_tools(SAMPLE_REPO, report_dest)
    tool_map = {t.tool_decl.name: t for t in tools}

    assert set(tool_map) == {
        "scan_repository_findings",
        "inspect_file_excerpt",
        "inspect_agents_config",
        "write_audit_report",
    }
    assert tool_map["scan_repository_findings"].tool_decl.min_scope == "READ_ONLY"
    assert tool_map["scan_repository_findings"].tool_decl.idempotent is True
    assert tool_map["write_audit_report"].tool_decl.min_scope == "WRITE_SAFE"
    assert tool_map["write_audit_report"].tool_decl.idempotent is False

    scan_json = json.loads(tool_map["scan_repository_findings"](max_findings=25))
    assert scan_json["target"] == "sample_agent_repo"
    assert state["scan_report"] is not None

    excerpt = json.loads(tool_map["inspect_file_excerpt"]("agent.py", 1, 10))
    assert excerpt["file_path"] == "agent.py"
    assert "1:" in excerpt["excerpt"]

    # Path traversal must be rejected
    try:
        tool_map["inspect_file_excerpt"]("../../etc/passwd", 1, 5)
        raised = False
    except ValueError:
        raised = True
    assert raised

    state["report_markdown_template"] = "# Test Report"
    write_res = json.loads(tool_map["write_audit_report"]("All critical issues documented."))
    assert write_res["ok"] is True
    written = report_dest.read_text(encoding="utf-8")
    assert "# Test Report" in written
    assert "All critical issues documented." in written


def test_extract_schema_valid_json_recovers_second_object() -> None:
    prose = (
        'Tool metadata: {"tool": "scan_repository_findings", "ok": true}\n'
        "Final JSON verdict:\n"
        '{"release_verdict": "BLOCK", "risk_summary": "Secret leak found.", '
        '"critical_or_high_count": 6, "top_remediations": [], '
        '"cortensor_readiness_note": "Fix OM006 before Portal rollout."}'
    )
    verdict = extract_schema_valid_json(prose, AuditVerdict)
    assert verdict is not None
    assert verdict.release_verdict == "BLOCK"
    assert verdict.critical_or_high_count == 6


def test_render_markdown_report_contains_all_sections() -> None:
    scan_rep = scan_repository(SAMPLE_REPO)
    verdict = AuditVerdict(
        release_verdict="BLOCK",
        risk_summary="Critical secret exposure and policy bypass.",
        critical_or_high_count=6,
        top_remediations=[
            RemediationAction(
                priority=1,
                rule_id="OM006",
                file_path="agent.py",
                action="Remove hardcoded API key.",
            )
        ],
        cortensor_readiness_note="Switch provider to openai + CORTENSOR_API_KEY.",
    )
    md = render_markdown_report(scan_rep, verdict)
    assert "# MinionAudit Report" in md
    assert "`BLOCK`" in md
    assert "`OM006`" in md


def test_offline_openminion_echo_runtime_end_to_end(tmp_path: Path) -> None:
    """Boot a real OpenMinion APIRuntime (echo provider) and verify session + MemoryBundle."""
    cfg_path = write_portable_config(
        tmp_path / "echo.agents.json",
        "echo",
        agent_id="auditor",
        storage_path=str(tmp_path / "state" / "openminion.db"),
    )
    bundle_path = tmp_path / "audit_memory.json"
    outcome = run_openminion_audit(
        SAMPLE_REPO,
        config_path=cfg_path,
        agent_id="auditor",
        session_id="test-echo-session",
        export_memory_path=bundle_path,
    )
    assert outcome.scan_report.target == "sample_agent_repo"
    assert outcome.verdict.release_verdict == "BLOCK"
    assert outcome.session_id == "test-echo-session"
    assert outcome.runtime_posture_summary["agent_id"] == "auditor"
    assert bundle_path.is_file()

    restored = MemoryBundle.from_json(bundle_path.read_text(encoding="utf-8"))
    assert restored.metadata["source"] == "minion-audit"
    assert restored.metadata["release_verdict"] == "BLOCK"
    assert len(restored.items) == len(outcome.scan_report.findings)

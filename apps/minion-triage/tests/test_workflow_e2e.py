"""End-to-end integration tests running the REAL OpenMinion 0.1.24 runtime stack."""

from __future__ import annotations

from pathlib import Path

from minion_triage.renderer import render_markdown_report, save_report_artifacts
from minion_triage.workflow import MinionTriageWorkflow, WorkflowOptions

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SAMPLE_REPO = PROJECT_ROOT / "fixtures" / "sample-repo"
ISSUES_DIR = PROJECT_ROOT / "fixtures" / "issues"


def test_e2e_python_issue_dry_run_denies_write_via_openminion_policy(
    tmp_path: Path,
) -> None:
    """Verify full OpenMinion 0.1 workflow with policy DENY on WRITE_SAFE Handoff/tool."""
    options = WorkflowOptions(
        issue_source=str(ISSUES_DIR / "issue_proration_zero_days.json"),
        repo_root=SAMPLE_REPO,
        output_dir=tmp_path / "out",
        runtime_root=tmp_path / "runtime",
        provider="local-replay",
        approve_write=False,
    )
    report = MinionTriageWorkflow(options).run()

    # Stage 1: TriageClassification grounded in real READ_ONLY tool invocations
    assert report.classification.severity == "P1-High"
    assert report.classification.root_cause_area == "billing/proration"
    by_path = {f.path: f for f in report.classification.verified_files}
    assert by_path["src/billing/proration.py"].exists is True
    assert by_path["src/billing/proration.py"].status == "verified"
    assert by_path["src/billing/legacy_tax.py"].exists is False
    assert by_path["src/billing/legacy_tax.py"].status == "stale_or_missing"

    # Stage 2: Bounded subagent() ReproPlan
    assert report.repro_plan.test_framework == "pytest"
    assert "ZeroDivisionError" in report.repro_plan.actual_behavior
    assert "calculate_prorated_credit" in report.repro_plan.test_stub_code

    # Stage 3: Policy gate DENIED disk write cleanly
    assert report.stub_written_path is None
    assert "DENIED BY POLICY" in report.stub_write_status
    assert any(a.decision == "deny" for a in report.telemetry.approvals)

    # Stage 4: APIRuntime.submit_turn() streamed TurnChunks & returned summary
    assert "418" in report.executive_summary
    stage_names = [s.stage for s in report.telemetry.stages]
    assert stage_names == [
        "classify_and_verify",
        "repro_and_test_stub",
        "policy_gated_stub_handoff",
        "executive_summary_stream",
    ]
    assert report.telemetry.stages[-1].stream_events >= 1
    assert len(report.telemetry.tool_invocations) >= 2


def test_e2e_python_issue_approved_write_persists_pytest_stub(tmp_path: Path) -> None:
    """Verify allow_once approval_callback permits Handoff -> stub_writer -> write_test_stub."""
    out_dir = tmp_path / "out"
    options = WorkflowOptions(
        issue_source=str(ISSUES_DIR / "issue_proration_zero_days.json"),
        repo_root=SAMPLE_REPO,
        output_dir=out_dir,
        runtime_root=tmp_path / "runtime",
        provider="local-replay",
        approve_write=True,
    )
    report = MinionTriageWorkflow(options).run()

    assert report.stub_written_path is not None
    written = Path(report.stub_written_path)
    assert written.is_file()
    content = written.read_text(encoding="utf-8")
    assert "def test_issue_418" in content
    assert any(
        a.tool_name == "transfer_to_stub_writer" and a.decision == "allow_once"
        for a in report.telemetry.approvals
    )
    assert any(
        a.tool_name == "write_test_stub" and a.decision == "allow_once"
        for a in report.telemetry.approvals
    )

    md_path, tel_path = save_report_artifacts(
        report,
        markdown_path=out_dir / "report.md",
        telemetry_path=out_dir / "telemetry.json",
    )
    md_text = md_path.read_text(encoding="utf-8")
    assert md_text.startswith("> [!WARNING]\n> **DEMO MODE: local-replay canned responses (no real model inference)**")
    assert "# MinionTriage Report" in md_text
    assert "OpenMinion 0.1 Execution Telemetry" in md_text
    assert tel_path.is_file()


def test_e2e_typescript_issue_generates_vitest_stub(tmp_path: Path) -> None:
    """Verify TypeScript bug fixture produces a Vitest stub and verifies cart.ts."""
    options = WorkflowOptions(
        issue_source=str(ISSUES_DIR / "issue_cart_coupon_stack.json"),
        repo_root=SAMPLE_REPO,
        output_dir=tmp_path / "out",
        runtime_root=tmp_path / "runtime",
        provider="local-replay",
        approve_write=True,
    )
    report = MinionTriageWorkflow(options).run()

    assert report.classification.severity == "P1-High"
    assert report.repro_plan.test_framework == "vitest"
    assert report.repro_plan.suggested_test_path.endswith(".test.ts")
    assert "vitest" in report.repro_plan.test_stub_code
    assert report.stub_written_path is not None
    assert Path(report.stub_written_path).is_file()


def test_e2e_security_issue_classifies_p0_critical(tmp_path: Path) -> None:
    """Verify security fixture classifies as P0-Critical and flags missing session_store.py."""
    options = WorkflowOptions(
        issue_source=str(ISSUES_DIR / "issue_revoked_token_cache.json"),
        repo_root=SAMPLE_REPO,
        output_dir=tmp_path / "out",
        runtime_root=tmp_path / "runtime",
        provider="local-replay",
        approve_write=False,
    )
    report = MinionTriageWorkflow(options).run()

    assert report.classification.severity == "P0-Critical"
    by_path = {f.path: f for f in report.classification.verified_files}
    assert by_path["src/auth/token_cache.py"].exists is True
    assert by_path["src/auth/session_store.py"].exists is False
    markdown = render_markdown_report(report)
    assert "P0-Critical" in markdown

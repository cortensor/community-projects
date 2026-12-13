"""End-to-end tests for the OpenMinion 0.1 PreMortemMinion swarm."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from premortem_minion.security import PermissionDeniedError
from premortem_minion.swarm import PreMortemOrchestrator, default_demo_target_dir


def test_e2e_swarm_breaks_patches_and_reverifies_demo_target(tmp_path: Path) -> None:
    demo_billing = default_demo_target_dir() / "billing_api.py"
    original_bytes = demo_billing.read_bytes()

    output_dir = tmp_path / "out"
    orchestrator = PreMortemOrchestrator(
        output_dir=output_dir,
        provider="deterministic",
        transport_mode="auto",
        auto_approve_sandbox=True,
    )
    summary = orchestrator.run()

    # Original source file in repo must remain untouched
    assert demo_billing.read_bytes() == original_bytes

    # Scorecard: 4 exploited -> 0 remaining after patch
    assert summary.before_evidence.total_scenarios == 4
    assert summary.before_evidence.vulnerabilities_found == 4
    assert summary.after_verification.passed is True
    assert summary.after_verification.vulnerabilities_remaining == 0

    # Report verification
    report_path = Path(summary.report_path)
    assert report_path.exists()
    report_text = report_path.read_text(encoding="utf-8")
    assert "4 vulnerabilities exploited -> 0 remaining after patch" in report_text
    assert "OpenMinion 0.1 SDK Building-Block Telemetry" in report_text

    # Dossier JSON verification
    dossier_path = Path(summary.dossier_path)
    assert dossier_path.exists()
    dossier = json.loads(dossier_path.read_text(encoding="utf-8"))
    assert dossier["before_vulnerabilities"] == 4
    assert dossier["after_vulnerabilities"] == 0
    assert dossier["reverification_passed"] is True

    t_sum = dossier["telemetry"]["summary"]
    assert t_sum["tool_calls"] >= 8
    assert t_sum["approvals_granted"] >= 4
    assert t_sum["approvals_denied"] == 0
    assert t_sum["memory_ops"] >= 3
    assert t_sum["subagent_handoffs"] >= 2
    assert t_sum["sdk_friction_findings"] >= 5


def test_e2e_swarm_fails_closed_when_approval_denied(tmp_path: Path) -> None:
    demo_billing = default_demo_target_dir() / "billing_api.py"
    original_bytes = demo_billing.read_bytes()

    orchestrator = PreMortemOrchestrator(
        output_dir=tmp_path / "denied_out",
        provider="deterministic",
        transport_mode="auto",
        auto_approve_sandbox=False,
        approval_callback=lambda _tool, _args, _aid: False,
    )

    with pytest.raises(PermissionDeniedError):
        orchestrator.run()

    assert demo_billing.read_bytes() == original_bytes
    assert orchestrator.telemetry.summary()["approvals_denied"] >= 1
    assert not (tmp_path / "denied_out" / "PREMORTEM_REPORT.md").exists()


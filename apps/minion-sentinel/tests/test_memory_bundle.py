from __future__ import annotations

from pathlib import Path

from minion_sentinel.memory_store import load_prior_repo_findings, record_audit_memory
from minion_sentinel.models import AuditFinding, AuditReport


def test_memory_bundle_roundtrip(tmp_path: Path) -> None:
    bundle_path = tmp_path / "sentinel_memory_bundle.json"
    report = AuditReport(
        repo_name="demo-repo",
        verdict="NEEDS_CHANGES",
        summary="Found 1 compliance issue.",
        findings=[
            AuditFinding(
                category="sdk_compliance",
                severity="medium",
                file_path="app.py",
                summary="Uses internal import.",
                recommendation="Import from openminion or openminion.api.",
            )
        ],
    )

    bundle = record_audit_memory(bundle_path, report, session_id="sess-1")
    assert len(bundle.items) == 1
    assert bundle.metadata["last_repo"] == "demo-repo"

    recalled = load_prior_repo_findings(bundle_path, "demo-repo")
    assert len(recalled) == 1
    assert recalled[0]["verdict"] == "NEEDS_CHANGES"
    assert load_prior_repo_findings(bundle_path, "other-repo") == []

"""Integration tests for AST import verification, path verification, and gated patch export."""

import json
from pathlib import Path

from driftguard.domain.models import VerdictStatus
from driftguard.domain.patch_formatter import build_unified_diff
from driftguard.tools.import_verify_tool import verify_python_symbol
from driftguard.tools.patch_export_tool import write_patch_bundle
from driftguard.tools.path_verify_tool import verify_repo_path

FIXTURE_ROOT = Path(__file__).resolve().parents[2] / "fixtures" / "sample_drifted_repo"


def test_detects_missing_import_and_valid_export() -> None:
    ok_res = json.loads(verify_python_symbol(str(FIXTURE_ROOT), "samplecli", "AuditEngine", "imp-ok"))
    assert ok_res["status"] == VerdictStatus.VERIFIED.value

    drift_res = json.loads(verify_python_symbol(str(FIXTURE_ROOT), "samplecli", "LegacyRunner", "imp-drift"))
    assert drift_res["status"] == VerdictStatus.DRIFT.value
    assert "LegacyRunner" in drift_res["actual"]


def test_detects_missing_repo_path_and_blocks_traversal() -> None:
    ok_res = json.loads(verify_repo_path(str(FIXTURE_ROOT), "docs/quickstart.md", "path-ok"))
    assert ok_res["status"] == VerdictStatus.VERIFIED.value

    drift_res = json.loads(verify_repo_path(str(FIXTURE_ROOT), "docs/legacy-guide.md", "path-drift"))
    assert drift_res["status"] == VerdictStatus.DRIFT.value

    esc_res = json.loads(verify_repo_path(str(FIXTURE_ROOT), "../secret.txt", "path-escape"))
    assert esc_res["status"] == VerdictStatus.INCONCLUSIVE.value


def test_patch_export_writes_only_inside_driftguard_patches(tmp_path: Path) -> None:
    doc = tmp_path / "docs" / "quickstart.md"
    doc.parent.mkdir(parents=True)
    original = "samplecli inspect demo --unknown-flag\n"
    doc.write_text(original, encoding="utf-8")

    diff = build_unified_diff("docs/quickstart.md", original, "samplecli inspect --name demo\n")
    out = json.loads(write_patch_bundle(str(tmp_path), "docs/quickstart.md", diff, "Fix missing --name flag"))
    assert out["written"] is True
    assert out["diff_file"].startswith(".driftguard/patches/")
    assert doc.read_text(encoding="utf-8") == original

"""End-to-end CLI tests for offline demo, patch export policy, and blocks listing."""

import json
from pathlib import Path
import shutil

from driftguard.cli.app import main

FIXTURE_ROOT = Path(__file__).resolve().parents[2] / "fixtures" / "sample_drifted_repo"


def test_cli_blocks_and_offline_audit_approval_modes(tmp_path: Path, capsys) -> None:
    assert main(["blocks"]) == 0
    captured = capsys.readouterr().out
    assert "MemoryBundle" in captured

    repo_copy = tmp_path / "repo_copy"
    shutil.copytree(FIXTURE_ROOT, repo_copy, ignore=shutil.ignore_patterns(".driftguard", "__pycache__"))
    doc_file = repo_copy / "docs" / "quickstart.md"
    before_text = doc_file.read_text(encoding="utf-8")

    deny_out = tmp_path / "out_deny"
    rc_deny = main(
        [
            "audit",
            str(repo_copy),
            "--cli-binaries",
            "samplecli",
            "--module",
            "samplecli",
            "--offline",
            "--approval",
            "deny",
            "--output-dir",
            str(deny_out),
        ]
    )
    assert rc_deny == 0
    deny_out_text = capsys.readouterr().out
    assert "DriftGuard Audit Report" in deny_out_text
    assert "Missing File" in deny_out_text
    assert "Broken Command" in deny_out_text
    assert "Removed Code" in deny_out_text
    assert "Docs say" in deny_out_text
    assert "Actual code" in deny_out_text
    assert "Protected" in deny_out_text
    assert not (repo_copy / ".driftguard" / "patches").exists()

    deny_report = json.loads((deny_out / "audit-report.json").read_text(encoding="utf-8"))
    assert len(deny_report["findings"]) == 3
    assert len(deny_report["patches"]) == 0

    allow_out = tmp_path / "out_allow"
    rc_allow = main(
        [
            "audit",
            str(repo_copy),
            "--cli-binaries",
            "samplecli",
            "--module",
            "samplecli",
            "--offline",
            "--approval",
            "allow_once",
            "--output-dir",
            str(allow_out),
        ]
    )
    assert rc_allow == 0
    allow_out_text = capsys.readouterr().out
    assert ".diff" in allow_out_text
    patches = list((repo_copy / ".driftguard" / "patches").glob("*.diff"))
    assert len(patches) == 1
    assert doc_file.read_text(encoding="utf-8") == before_text
    assert (allow_out / "audit-report.md").is_file()
    assert (allow_out / "trace-metrics.json").is_file()

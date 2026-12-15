"""Tests for OpenMinion 0.1.27 tools, APIRuntime building-block probes, and CLI."""

from __future__ import annotations

import json
from pathlib import Path

from proof_auditor.agent import probe_building_blocks
from proof_auditor.cli import main
from proof_auditor.tools import (
    inspect_project_manifest,
    scan_workspace_rules,
    write_audit_report,
)


def test_tool_functions_and_manifest_check(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("# Sample App\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text("[project]\nname='sample'\n", encoding="utf-8")
    (tmp_path / "app.py").write_text("print('safe')\n", encoding="utf-8")

    scan_out = json.loads(scan_workspace_rules(str(tmp_path)))
    assert scan_out["verdict"] == "PASS"
    assert scan_out["score"] == 100

    manifest_out = json.loads(inspect_project_manifest(str(tmp_path)))
    assert manifest_out["has_pyproject_toml"] is True
    assert manifest_out["manifest_ready"] is False
    assert "PROJECTS.yml" in manifest_out["missing_required_files"]

    out_file = tmp_path / "out" / "report.md"
    write_out = json.loads(write_audit_report(str(out_file), "# Report\n"))
    assert write_out["written"] is True
    assert out_file.read_text(encoding="utf-8") == "# Report\n"


def test_openminion_runtime_probe_building_blocks(tmp_path: Path) -> None:
    state_dir = tmp_path / "om-state"
    report = probe_building_blocks(
        provider="ollama",
        model="qwen2.5:1.5b",
        state_dir=state_dir,
    )
    assert report["provider"] == "ollama"
    assert report["model"] == "qwen2.5:1.5b"
    assert report["session_store_type"] == "SessionStore"
    assert report["security_policy_type"] == "SecurityPolicyEngine"
    assert len(report["custom_tools_bound"]) == 3
    assert isinstance(report["runtime_posture"], dict)
    assert isinstance(report["capability_report"], dict)


def test_cli_scan_and_probe(tmp_path: Path, capsys) -> None:
    (tmp_path / "clean.py").write_text("x = 1 + 1\n", encoding="utf-8")
    exit_code = main(["scan", str(tmp_path), "--json"])
    assert exit_code == 0
    captured = json.loads(capsys.readouterr().out)
    assert captured["verdict"] == "PASS"

    probe_out = tmp_path / "probe.json"
    probe_exit = main(
        [
            "probe",
            "--provider",
            "ollama",
            "--model",
            "qwen2.5:1.5b",
            "--state-dir",
            str(tmp_path / "probe-state"),
            "--output",
            str(probe_out),
        ]
    )
    assert probe_exit == 0
    assert probe_out.is_file()
    saved = json.loads(probe_out.read_text(encoding="utf-8"))
    assert saved["session_store_type"] == "SessionStore"

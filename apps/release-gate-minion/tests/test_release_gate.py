"""Unit tests for ReleaseGate Minion tools, OpenMinion @tool declarations, and config schema."""

from __future__ import annotations

import json
from pathlib import Path

from openminion import OpenMinionConfig
from release_gate_minion import APP_ROOT, ReleaseVerdict
from tools_impl import (
    check_release_docs,
    inspect_repo_manifest,
    scan_secrets_and_hygiene,
    write_release_brief,
)


def test_tool_scopes_enforce_read_only_vs_write_gate() -> None:
    assert inspect_repo_manifest.tool_decl.min_scope == "READ_ONLY"
    assert inspect_repo_manifest.tool_decl.idempotent is True
    assert scan_secrets_and_hygiene.tool_decl.min_scope == "READ_ONLY"
    assert check_release_docs.tool_decl.min_scope == "READ_ONLY"
    assert write_release_brief.tool_decl.min_scope == "WRITE_SAFE"
    assert write_release_brief.tool_decl.idempotent is False


def test_clean_sample_passes_all_scanners() -> None:
    repo = APP_ROOT / "samples" / "clean-cortensor-plugin"
    manifest = inspect_repo_manifest(str(repo))
    secrets = scan_secrets_and_hygiene(str(repo))
    docs = check_release_docs(str(repo))

    assert manifest["has_license"] is True
    assert manifest["license_kind"] == "MIT"
    assert manifest["version_mismatch"] is False
    assert manifest["unpinned_dependencies"] == []
    assert secrets["finding_count"] == 0
    assert docs["docs_complete"] is True


def test_leaked_sample_detects_secrets_missing_license_and_version_mismatch() -> None:
    repo = APP_ROOT / "samples" / "leaked-token-router"
    manifest = inspect_repo_manifest(str(repo))
    secrets = scan_secrets_and_hygiene(str(repo))

    assert manifest["has_license"] is False
    assert manifest["version_mismatch"] is True
    assert secrets["critical_count"] >= 2
    assert secrets["high_count"] >= 1
    rules = {f["rule"] for f in secrets["findings"]}
    assert "committed_secret_file" in rules
    assert "hardcoded_api_key" in rules
    assert "unsafe_wildcard_bind" in rules


def test_incomplete_sample_flags_docs_and_unpinned_deps() -> None:
    repo = APP_ROOT / "samples" / "incomplete-hackathon-app"
    manifest = inspect_repo_manifest(str(repo))
    docs = check_release_docs(str(repo))

    assert "openminion" in manifest["unpinned_dependencies"]
    assert "WHAT_WE_LEARNED.md" in docs["missing_docs"]
    assert docs["readme_has_run_command"] is False


def test_write_release_brief_creates_markdown_report(tmp_path: Path) -> None:
    res = write_release_brief(str(tmp_path), "APPROVE_RELEASE", "All checks passed cleanly.")
    assert res["written"] is True
    written = (tmp_path / "RELEASE_GATE_REPORT.md").read_text(encoding="utf-8")
    assert "APPROVE_RELEASE" in written
    assert "All checks passed cleanly." in written


def test_configs_validate_against_openminion_config_schema() -> None:
    for name in ("ollama.json", "cortensor.json"):
        raw = json.loads((APP_ROOT / "configs" / name).read_text(encoding="utf-8"))
        cfg = OpenMinionConfig.from_dict(raw)
        assert cfg.default_agent == "release_gate"
        assert "release_gate" in cfg.agents
        assert "security_reviewer" in cfg.agents


def test_release_verdict_pydantic_schema() -> None:
    v = ReleaseVerdict(
        repo_name="clean-cortensor-plugin",
        verdict="APPROVE_RELEASE",
        score=98,
        blockers=[],
        warnings=[],
        recommended_actions=["Tag v0.2.0"],
        report_written=True,
    )
    assert v.verdict == "APPROVE_RELEASE"
    assert v.score == 98

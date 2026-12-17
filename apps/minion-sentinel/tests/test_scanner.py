from __future__ import annotations

from pathlib import Path

import pytest

from minion_sentinel.scanner import (
    check_openminion_sdk_usage,
    list_repo_files,
    scan_repo_secrets,
    write_release_audit_file,
)


FIXTURE_REPO = Path(__file__).resolve().parents[1] / "fixtures" / "sample_hackathon_repo"


def test_list_repo_files_detects_structure() -> None:
    summary = list_repo_files(FIXTURE_REPO)
    assert summary["repo_name"] == "sample_hackathon_repo"
    assert summary["has_readme"] is True
    assert summary["has_tests"] is True
    assert summary["has_pyproject"] is False


def test_scan_repo_secrets_flags_and_redacts_secret() -> None:
    result = scan_repo_secrets(FIXTURE_REPO)
    assert result["secret_hits"] == 1
    hit = result["findings"][0]
    assert hit["file_path"] == "agent_app.py"
    assert "demo-placeholder-key-123456" not in hit["redacted_match"]
    assert "..." in hit["redacted_match"]


def test_check_openminion_sdk_usage_flags_internal_imports() -> None:
    result = check_openminion_sdk_usage(FIXTURE_REPO)
    assert result["uses_openminion_sdk"] is True
    assert len(result["public_imports"]) == 1
    assert len(result["internal_or_unsupported_imports"]) == 1
    assert (
        result["internal_or_unsupported_imports"][0]["module"]
        == "openminion.modules.llm"
    )
    assert result["readme_checks"]["present"] is True
    assert result["readme_checks"]["has_setup_steps"] is False


def test_sentinel_own_package_has_no_internal_openminion_imports() -> None:
    pkg_root = Path(__file__).resolve().parents[1] / "src"
    result = check_openminion_sdk_usage(pkg_root)
    assert result["uses_openminion_sdk"] is True
    assert result["internal_or_unsupported_imports"] == []


def test_write_release_audit_file_blocks_path_traversal(tmp_path: Path) -> None:
    with pytest.raises(ValueError):
        write_release_audit_file(tmp_path, "bad", filename="../escape.md")
    res = write_release_audit_file(tmp_path, "# Audit\n", filename="RELEASE_AUDIT.md")
    assert res["written"] is True
    assert (tmp_path / "RELEASE_AUDIT.md").read_text(encoding="utf-8") == "# Audit\n"

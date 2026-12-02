"""Unit tests for MinionCheck OpenMinion tools and structured output models."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from minioncheck.models import Finding, TriageReport
from minioncheck.tools import (
    check_secret_hygiene,
    check_submission_checklist,
    scan_repository_structure,
)


def test_scan_repository_structure_detects_openminion(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text("# Demo\n", encoding="utf-8")
    (tmp_path / "pyproject.toml").write_text("[project]\nname='demo'\n", encoding="utf-8")
    (tmp_path / "app.py").write_text("from openminion import Agent\n", encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_app.py").write_text("def test_ok(): assert True\n", encoding="utf-8")

    result = json.loads(scan_repository_structure(str(tmp_path)))
    assert result["repo_name"] == tmp_path.name
    assert result["has_readme"] is True
    assert result["has_pyproject"] is True
    assert "app.py" in result["openminion_sdk_files"]
    assert "tests/test_app.py" in result["test_files"]


def test_check_secret_hygiene_flags_env_and_keys(tmp_path: Path) -> None:
    (tmp_path / ".env").write_text("API_KEY=secret\n", encoding="utf-8")
    fake_key = "sk-" + "1234567890abcdefghij123456"
    (tmp_path / "leak.py").write_text(f"KEY = '{fake_key}'\n", encoding="utf-8")

    result = json.loads(check_secret_hygiene(str(tmp_path)))
    assert result["clean"] is False
    assert ".env" in result["env_files_present"]
    assert len(result["secret_pattern_hits"]) == 1
    assert result["secret_pattern_hits"][0]["file"] == "leak.py"


def test_check_secret_hygiene_passes_clean_repo(tmp_path: Path) -> None:
    (tmp_path / ".env.example").write_text("GEMINI_API_KEY=\n", encoding="utf-8")
    (tmp_path / "clean.py").write_text("import os\nKEY = os.getenv('GEMINI_API_KEY')\n", encoding="utf-8")

    result = json.loads(check_secret_hygiene(str(tmp_path)))
    assert result["clean"] is True
    assert result["env_files_present"] == []
    assert result["secret_pattern_hits"] == []


def test_check_submission_checklist_validates_sections(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text(
        "# Project\n\n## Install\npip install .\n\n## Building Blocks Tested\nTools\n\n## What We Learned\nNotes\n\n## Demo\nVideo\n",
        encoding="utf-8",
    )
    result = json.loads(check_submission_checklist(str(tmp_path)))
    assert result["has_readme"] is True
    assert result["missing_sections"] == []
    assert result["has_setup_steps"] is True
    assert result["mentions_demo_or_video"] is True


def test_scan_repository_missing_path_raises(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="does not exist"):
        scan_repository_structure(str(tmp_path / "nonexistent"))


def test_triage_report_model_validation() -> None:
    report = TriageReport(
        repo_name="minioncheck",
        overall_status="READY",
        readiness_score=95,
        findings=[
            Finding(
                category="security",
                severity="pass",
                message="No leaked secrets found.",
            )
        ],
        recommended_actions=["Record 1-5 min demo video."],
        summary="Repository passes all checks.",
    )
    assert report.readiness_score == 95
    assert report.overall_status == "READY"

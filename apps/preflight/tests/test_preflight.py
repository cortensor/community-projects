"""Unit tests for Preflight's deterministic checks, schema and report rendering."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from preflight.checks import collect_repo_facts, read_repo_file
from preflight.report import render_report
from preflight.schema import RUBRIC, SubmissionReview


def _write(root: Path, rel: str, text: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def test_collect_repo_facts_detects_submission_signals(tmp_path: Path) -> None:
    _write(tmp_path, "README.md", "# Demo\n## Install\npip install -r requirements.txt\n## Run\npython main.py\nUses openminion Agent.\n")
    _write(tmp_path, "LICENSE", "MIT License\n\nCopyright ...")
    _write(tmp_path, ".gitignore", ".env\n.venv/\n")
    _write(tmp_path, "requirements.txt", "openminion==0.1.27\n")
    _write(tmp_path, "main.py", "from openminion import Agent, tool\n\n@tool(min_scope='READ_ONLY')\ndef ping() -> str:\n    return 'pong'\n")
    _write(tmp_path, "tests/test_main.py", "def test_ok():\n    assert True\n")
    _write(tmp_path, "BUILDING_BLOCKS_TESTED.md", "Agent worked. Closure gate broke once.\n")
    _write(tmp_path, "WHAT_WE_LEARNED.md", "We recommend the SDK should retry the closure judge.\n")
    _write(tmp_path, "notes.md", "Demo: https://youtu.be/abc123\n")
    _write(tmp_path, "secret.py", 'API_KEY = "abcdef1234567890abcdef1234567890"\n')

    facts = collect_repo_facts(str(tmp_path))

    assert facts.readme["path"] == "README.md"
    assert facts.readme["mentions_install"] and facts.readme["mentions_run"]
    assert facts.license["kind"] == "MIT"
    assert facts.gitignore["ignores_env"] is True
    assert facts.tests["count"] == 1
    assert facts.notes["building_blocks_tested"]["path"] == "BUILDING_BLOCKS_TESTED.md"
    assert facts.notes["what_we_learned"]["path"] == "WHAT_WE_LEARNED.md"
    assert facts.openminion["pins"] == ["0.1.27"]
    assert facts.openminion["python_files_importing_openminion"] == 1
    assert facts.openminion["tool_decorators_found"] == 1
    assert [link["url"] for link in facts.demo_links] == ["https://youtu.be/abc123"]
    assert any(hit["pattern"] == "assigned_secret" for hit in facts.secret_hits)


def test_secret_scanner_ignores_placeholders(tmp_path: Path) -> None:
    _write(tmp_path, "README.md", "# demo\n")
    _write(tmp_path, "config.py", 'API_KEY = "your-api-key-example-placeholder"\n')
    facts = collect_repo_facts(str(tmp_path))
    assert facts.secret_hits == []


def test_read_repo_file_rejects_path_escape(tmp_path: Path) -> None:
    outside = tmp_path.parent / "outside-preflight-test.txt"
    outside.write_text("secret", encoding="utf-8")
    repo = tmp_path / "repo"
    repo.mkdir()
    _write(repo, "README.md", "x" * 500)
    try:
        with pytest.raises(ValueError):
            read_repo_file(str(repo), "../outside-preflight-test.txt")
        text = read_repo_file(str(repo), "README.md", max_chars=100)
        assert len(text) < 500 and text.endswith("...[truncated]")
    finally:
        outside.unlink()


def test_submission_review_coerces_and_fills_missing_criteria() -> None:
    payload = {
        "verdict": "Needs-Work",
        "score": "120",
        "summary": ["First sentence.", "Second sentence."],
        "criteria": [
            {"id": "license", "status": "fail", "evidence": ["No LICENSE file.", "Only README."]},
            {"id": "readme_setup_and_run", "status": "PASS", "evidence": "Has install and run."},
        ],
        "top_fixes": "Add a LICENSE file",
    }
    review = SubmissionReview.model_validate(payload)
    assert review.verdict == "needs_work"
    assert review.score == 100
    assert review.summary == "First sentence. Second sentence."
    assert review.top_fixes == ["Add a LICENSE file"]
    assert review.criteria[0].id == "readme_setup_and_run"
    assert review.criteria[1].evidence == "No LICENSE file. Only README."
    assert len(review.criteria) == len(RUBRIC)
    missing = review.by_id("demo_video")
    assert missing is not None and missing.status == "warn"


def test_render_report_contains_sections(tmp_path: Path) -> None:
    _write(tmp_path, "README.md", "# demo\n")
    facts = collect_repo_facts(str(tmp_path))
    review = SubmissionReview.model_validate(
        {
            "repo": "demo",
            "verdict": "needs_work",
            "score": 55,
            "summary": "Needs a license.",
            "criteria": [
                {"id": cid, "status": "warn", "evidence": "checked"} for cid, _ in RUBRIC
            ],
            "top_fixes": ["Add LICENSE"],
            "sdk_usage_note": "Imports openminion.",
        }
    )
    text = render_report(review, facts, {"model": "test-model", "tokens": 123})
    assert "# Preflight report: demo" in text
    assert "`license`" in text
    assert "Add LICENSE" in text
    assert "- model: test-model" in text
    assert json.dumps("ok")  # keep json import used by future assertions

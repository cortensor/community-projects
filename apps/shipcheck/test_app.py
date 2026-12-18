"""Tool-logic tests: no model or network needed."""
from pathlib import Path

from app import audit_repo, audit_submission, deadline_status

ROOT = Path(__file__).parent


def test_broken_sample_is_no_go():
    result = audit_repo(ROOT / "sample-broken-repo")
    assert result["verdict"] == "NO-GO"
    assert result["score"] < 85
    assert result["leaks"], "hardcoded password must be flagged"


def test_own_repo_scores_high():
    result = audit_repo(ROOT)
    assert result["score"] >= 85, result["checks"]
    assert result["verdict"] == "GO"
    assert not result["leaks"]


def test_audit_tool_text():
    text = audit_submission(str(ROOT / "sample-broken-repo"))
    assert "NO-GO" in text and "FAIL" in text


def test_deadline_status_lists_cortensor():
    assert "Cortensor Hackathon #5" in deadline_status()

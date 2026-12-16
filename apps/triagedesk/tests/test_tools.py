"""Offline tests for the deterministic tools (no model, no network).

Run: python -m pytest tests/ -q   (or: python tests/test_tools.py)
"""
import json
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from triage_tools import find_similar, score_issue  # noqa: E402

# @tool wraps the function; call the underlying callable if exposed.
score = getattr(score_issue, "func", score_issue)
similar = getattr(find_similar, "func", find_similar)


def test_critical_bug_needs_repro():
    out = json.loads(score("Agent crashes on startup",
                           "crash on startup, cannot login, does not work"))
    assert out["type"] == "bug"
    assert out["severity"] == "critical"
    assert "needs-repro" in out["labels"]
    assert "version" in out["missing_info"]


def test_feature_request():
    out = json.loads(score("Please add support for custom base URL",
                           "feature request: support for ollama endpoints"))
    assert out["type"] == "feature"


def test_duplicate_detection():
    out = json.loads(similar("Agent crashes on startup with config error"))
    ids = [d["id"] for d in out["possible_duplicates"]]
    assert 101 in ids


if __name__ == "__main__":
    test_critical_bug_needs_repro()
    test_feature_request()
    test_duplicate_detection()
    print("3/3 tool tests passed")

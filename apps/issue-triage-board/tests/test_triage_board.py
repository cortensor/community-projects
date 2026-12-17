import datetime
import json
import os
import tempfile
import pytest

import triage_board


def test_parse_date():
    dt = triage_board.parse_date("2026-01-10T10:00:00Z")
    assert dt is not None
    assert dt.year == 2026
    assert dt.month == 1
    assert dt.day == 10

    assert triage_board.parse_date("") is None
    assert triage_board.parse_date("invalid") is None


def test_pre_analyze_issues():
    issues = [
        {
            "number": 1,
            "title": "Crash on startup",
            "body": "App crashes",
            "labels": ["bug"],
            "created_at": "2020-01-01T00:00:00Z",
            "updated_at": "2020-01-01T00:00:00Z"
        },
        {
            "number": 2,
            "title": "Crash on startup",
            "body": "Duplicate crash",
            "labels": ["bug"],
            "created_at": "2026-02-01T00:00:00Z",
            "updated_at": "2026-02-01T00:00:00Z"
        }
    ]
    now = datetime.datetime(2026, 12, 14, tzinfo=datetime.timezone.utc)
    analyzed = triage_board.pre_analyze_issues(issues, now=now)

    assert len(analyzed) == 2
    # Issue 1 is very old, should be stale (>90d inactive)
    assert analyzed[0]["_is_stale"] is True
    assert analyzed[0]["_age_days"] > 2000

    # Near duplicate detection (ratio >= 0.72)
    dup_val = analyzed[1]["_suggested_duplicate_of"] or analyzed[0]["_suggested_duplicate_of"]
    assert dup_val is not None


def test_should_retry_helper():
    # Empty or unverified closure judgment text should trigger retry
    assert triage_board.should_retry("") is True
    assert triage_board.should_retry("openminion: [act] closure judgment unavailable; turn marked unverified and stopped...") is True
    assert triage_board.should_retry("random non-json text") is True

    # Valid JSON array should not trigger retry
    valid_json = '[{"number": 1, "category": "bug", "priority": "P0", "labels": [], "duplicate_of": null, "summary": "test", "next_action": "fix"}]'
    assert triage_board.should_retry(valid_json) is False


def test_extract_json_from_text():
    # Clean JSON
    raw = '[{"number": 1, "category": "bug", "priority": "P0", "labels": [], "duplicate_of": null, "summary": "test", "next_action": "fix"}]'
    parsed = triage_board.extract_json_from_text(raw)
    assert isinstance(parsed, list)
    assert parsed[0]["number"] == 1

    # Fenced JSON
    fenced = "Here is your json:\n```json\n[{\"number\": 2, \"category\": \"feature\", \"priority\": \"P1\", \"labels\": [], \"duplicate_of\": null, \"summary\": \"feat\", \"next_action\": \"build\"}]\n```\nHope this helps."
    parsed2 = triage_board.extract_json_from_text(fenced)
    assert parsed2[0]["number"] == 2

    # Invalid JSON raises ValueError
    with pytest.raises(ValueError):
        triage_board.extract_json_from_text("no json here at all")


def test_validate_classifications():
    expected = [101, 102]
    valid_class = [
        {"number": 101, "category": "bug", "priority": "P0", "labels": [], "duplicate_of": None, "summary": "s1", "next_action": "a1"},
        {"number": 102, "category": "feature", "priority": "P1", "labels": [], "duplicate_of": None, "summary": "s2", "next_action": "a2"}
    ]
    errors = triage_board.validate_classifications(valid_class, expected)
    assert errors == []

    # Missing issue 102, extra issue 103
    bad_class = [
        {"number": 101, "category": "bug", "priority": "P0", "labels": [], "duplicate_of": None, "summary": "s1", "next_action": "a1"},
        {"number": 103, "category": "invalid_cat", "priority": "INVALID", "labels": [], "duplicate_of": None, "summary": "s3", "next_action": "a3"}
    ]
    errors2 = triage_board.validate_classifications(bad_class, expected)
    assert len(errors2) > 0


def test_heuristic_classify():
    issues = [
        {
            "number": 101,
            "title": "Null pointer crash",
            "body": "Crash",
            "labels": ["bug"],
            "created_at": "2026-11-01T00:00:00Z",
            "updated_at": "2026-11-01T00:00:00Z"
        }
    ]
    analyzed = triage_board.pre_analyze_issues(issues, now=datetime.datetime(2026, 12, 14, tzinfo=datetime.timezone.utc))
    res = triage_board.heuristic_classify(analyzed)
    assert len(res) == 1
    assert res[0]["category"] == "bug"
    assert res[0]["priority"] in ("P0", "P1")


def test_render_report_and_memory():
    with tempfile.TemporaryDirectory() as tmpdir:
        mem_path = os.path.join(tmpdir, "memory.json")
        issues = [
            {
                "number": 101,
                "title": "Test bug",
                "body": "Bug body",
                "labels": ["bug"],
                "created_at": "2026-11-01T00:00:00Z",
                "updated_at": "2026-11-01T00:00:00Z",
                "author": "tester",
                "url": "https://github.com/test/repo/issues/101"
            }
        ]
        analyzed = triage_board.pre_analyze_issues(issues, now=datetime.datetime(2026, 12, 14, tzinfo=datetime.timezone.utc))
        classifications = [
            {
                "number": 101,
                "category": "bug",
                "priority": "P1",
                "labels": ["bug"],
                "duplicate_of": None,
                "summary": "Test bug summary",
                "next_action": "Fix bug"
            }
        ]
        
        stats = triage_board.save_memory(mem_path, "test/repo", analyzed, classifications)
        assert stats["new"] == 1
        assert stats["changed"] == 0
        assert stats["unchanged"] == 0

        report = triage_board.render_report("test/repo", analyzed, classifications, stats)
        assert "# Issue Triage Report: test/repo" in report
        assert "Test bug" in report
        assert "P1" in report


def test_classification_model_validation_helper():
    if not triage_board.PYDANTIC_AVAILABLE:
        pytest.skip("pydantic not available")
    
    data = {
        "number": 101,
        "category": "bug",
        "priority": "P0",
        "labels": ["bug"],
        "duplicate_of": None,
        "summary": "Test summary",
        "next_action": "Fix it"
    }
    model = triage_board.Classification(**data)
    assert model.number == 101
    assert model.category == "bug"


def test_build_per_issue_prompt_contains_number():
    issue = {
        "number": 105,
        "title": "Fix typo",
        "body": "Typo body",
        "labels": ["docs"],
        "_age_days": 5,
        "_is_stale": False,
        "_suggested_duplicate_of": None
    }
    prompt = triage_board.build_per_issue_prompt(issue)
    assert "105" in prompt
    assert "Fix typo" in prompt

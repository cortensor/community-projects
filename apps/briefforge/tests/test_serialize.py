"""Tests for serializing a finalized markdown brief into the typed model."""

from pathlib import Path

from briefforge.serialize import brief_markdown_to_model

SAMPLE = """# Research Brief: Example Topic

## Overview
Example is a thing that does stuff [Example Docs](https://example.com/docs).

## Key Findings
- **Fast:** It runs quickly [1].
- **Free:** It costs nothing [1].
- A claim with no citation at all.

## Limitations
Docs are sparse [1].

## Sources
1. [Example Docs](https://example.com/docs)
"""


def test_serialize_sample():
    brief = brief_markdown_to_model(SAMPLE, "Example Topic")
    assert brief.topic == "Example Topic"
    assert "Example is a thing" in brief.executive_summary
    assert "example.com/docs" not in brief.executive_summary  # link text stripped
    assert len(brief.key_findings) == 2  # uncited bullet dropped
    assert brief.key_findings[0].citations == ["https://example.com/docs"]
    assert brief.sources[0].url == "https://example.com/docs"
    assert brief.limitations


def test_serialize_real_run_brief():
    """The run-2 brief file must serialize with every finding cited."""
    path = Path(__file__).resolve().parent.parent / "briefs" / (
        "local-first-ai-agent-frameworks-persistent-memory.md"
    )
    if not path.exists():
        import pytest

        pytest.skip("run-2 brief file not present")
    brief = brief_markdown_to_model(
        path.read_text(encoding="utf-8"),
        "local-first AI agent frameworks persistent memory",
    )
    assert brief.sources, "expected fetched sources"
    assert brief.key_findings, "expected findings"
    for finding in brief.key_findings:
        assert finding.citations, f"finding without citation: {finding.claim[:60]}"

"""Tests for BriefForge's typed output models."""

import pytest
from pydantic import ValidationError

from briefforge.models import Finding, ResearchBrief, SourceRef


def test_brief_requires_findings_with_citations():
    brief = ResearchBrief(
        topic="t",
        executive_summary="s",
        key_findings=[Finding(claim="c", citations=["https://example.com"])],
        sources=[SourceRef(title="Example", url="https://example.com")],
    )
    assert brief.key_findings[0].claim == "c"


def test_brief_rejects_missing_topic():
    with pytest.raises(ValidationError):
        ResearchBrief(executive_summary="s", key_findings=[], sources=[])


def test_brief_json_round_trip():
    brief = ResearchBrief(
        topic="t",
        executive_summary="s",
        key_findings=[Finding(claim="c", citations=["https://example.com"])],
        sources=[SourceRef(title="E", url="https://example.com")],
        open_questions=["q?"],
        limitations=["l"],
    )
    restored = ResearchBrief.model_validate_json(
        brief.model_dump_json(ensure_ascii=False)
    )
    assert restored == brief

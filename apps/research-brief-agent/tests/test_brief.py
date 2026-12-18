"""Unit tests for brief parsing/validation/rendering — no model call needed.

Covers the output contract hardened after real local-model runs: JSON
briefs, prose answers rendered from the agent's own sentences + tool
telemetry, and rejection of empty/refusal/unsourced output.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from brief_agent.brief import (
    BriefValidationError,
    parse_and_validate,
    parse_brief,
    render_markdown,
    slugify,
    validate_brief,
)

VENUS_OBSERVED = [{"title": "Venus", "url": "https://en.wikipedia.org/wiki/Venus"}]

# Prose answer in the shape a small local model actually returned after a
# genuine Wikipedia fetch (fixture, not a shipped brief).
VENUS_PROSE = (
    "Venus is the second planet from the Sun and the hottest planet in the "
    "solar system. Its atmosphere is very thick and dominated by carbon "
    "dioxide. Surface pressure is about 92 times that of Earth. Surface "
    "temperatures are hot enough to melt lead. "
    "Source: https://en.wikipedia.org/wiki/Venus\n"
    "Next steps:\n"
    "- Compare Venus with Earth on size and rotation.\n"
    "- Check current Venus mission plans.\n"
)


def test_parse_valid_json():
    text = """Here is the brief:
{"summary": "X is Y.", "key_points": ["P1.", "P2."],
 "sources": [{"title": "T", "url": "https://example.com"}],
 "next_steps": ["Do Z."]}"""
    brief = parse_brief("X", text)
    assert brief.summary == "X is Y."
    assert brief.key_points == ["P1.", "P2."]
    assert brief.sources == [{"title": "T", "url": "https://example.com"}]
    assert brief.next_steps == ["Do Z."]
    assert "Parsed" in brief.parse_note


def test_json_brief_passes_validation_with_observed_source():
    text = (
        '{"summary": "Venus is hot.", "key_points": ["Thick CO2 air.", '
        '"Pressure is 92 atm."], "sources": [{"title": "Venus", '
        '"url": "https://en.wikipedia.org/wiki/Venus"}], '
        '"next_steps": ["Compare with Earth."]}'
    )
    brief = parse_and_validate("Venus", text, VENUS_OBSERVED)
    assert brief.sources == VENUS_OBSERVED
    assert validate_brief(brief, {"https://en.wikipedia.org/wiki/Venus"}) == []


def test_prose_fixture_renders_structured_brief():
    brief = parse_and_validate("Venus", VENUS_PROSE, VENUS_OBSERVED)
    assert brief.summary.startswith("Venus is the second planet")
    assert len(brief.key_points) >= 2
    assert brief.sources == VENUS_OBSERVED
    assert len(brief.next_steps) == 2
    assert "prose" in brief.parse_note


def test_prose_without_inline_url_uses_tool_telemetry():
    prose = (
        "Venus is the second planet from the Sun. Its atmosphere is thick "
        "and mostly carbon dioxide. The surface is hot enough to melt lead.\n"
        "Next steps:\n- Compare with Earth.\n"
    )
    brief = parse_and_validate("Venus", prose, VENUS_OBSERVED)
    assert brief.sources == VENUS_OBSERVED


def test_prose_sentences_kept_verbatim():
    brief = parse_brief("Venus", VENUS_PROSE, VENUS_OBSERVED)
    assert "atmosphere is very thick" in brief.key_points[0]


def test_empty_reply_rejected():
    with pytest.raises(BriefValidationError) as exc:
        parse_and_validate("X", "", [])
    assert any("empty" in e for e in exc.value.errors)


def test_refusal_rejected():
    text = (
        '{"summary": "I cannot find information about that topic.", '
        '"key_points": ["A.", "B."], "sources": [{"title": "T", '
        '"url": "https://example.com"}], "next_steps": ["Retry."]}'
    )
    with pytest.raises(BriefValidationError) as exc:
        parse_and_validate("X", text, [{"title": "T", "url": "https://example.com"}])
    assert any("refusal" in e for e in exc.value.errors)


def test_missing_sources_rejected():
    text = (
        '{"summary": "S.", "key_points": ["A.", "B."], "sources": [], '
        '"next_steps": ["N."]}'
    )
    with pytest.raises(BriefValidationError) as exc:
        parse_and_validate("X", text, [])
    assert any("no source" in e for e in exc.value.errors)


def test_unobserved_source_rejected():
    text = (
        '{"summary": "S.", "key_points": ["A.", "B."], "sources": '
        '[{"title": "Made up", "url": "https://example.com/invented"}], '
        '"next_steps": ["N."]}'
    )
    with pytest.raises(BriefValidationError) as exc:
        parse_and_validate("X", text, VENUS_OBSERVED)
    assert any("not observed" in e for e in exc.value.errors)


def test_empty_key_points_rejected():
    text = (
        '{"summary": "S.", "key_points": [], "sources": [{"title": "Venus", '
        '"url": "https://en.wikipedia.org/wiki/Venus"}], '
        '"next_steps": ["N."]}'
    )
    with pytest.raises(BriefValidationError) as exc:
        parse_and_validate("Venus", text, VENUS_OBSERVED)
    assert any("key_points" in e for e in exc.value.errors)


def test_missing_next_steps_rejected():
    text = (
        '{"summary": "S.", "key_points": ["A.", "B."], "sources": '
        '[{"title": "Venus", "url": "https://en.wikipedia.org/wiki/Venus"}], '
        '"next_steps": []}'
    )
    with pytest.raises(BriefValidationError) as exc:
        parse_and_validate("Venus", text, VENUS_OBSERVED)
    assert any("next_steps" in e for e in exc.value.errors)


def test_non_http_source_rejected():
    text = (
        '{"summary": "S.", "key_points": ["A.", "B."], "sources": '
        '[{"title": "Local", "url": "file:///etc/passwd"}], '
        '"next_steps": ["N."]}'
    )
    with pytest.raises(BriefValidationError):
        parse_and_validate("X", text, [{"title": "Local", "url": "file:///etc/passwd"}])


def test_placeholder_summary_rejected():
    text = (
        '{"summary": "", "key_points": ["A.", "B."], "sources": '
        '[{"title": "Venus", "url": "https://en.wikipedia.org/wiki/Venus"}], '
        '"next_steps": ["N."]}'
    )
    with pytest.raises(BriefValidationError) as exc:
        parse_and_validate("Venus", text, VENUS_OBSERVED)
    assert any("empty" in e for e in exc.value.errors)


def test_render_markdown_contains_sections():
    brief = parse_brief(
        "X",
        '{"summary": "S.", "key_points": ["P."], '
        '"sources": [{"title": "T", "url": "https://example.com"}], '
        '"next_steps": ["N."]}',
    )
    md = render_markdown(brief, provider="ollama", model="qwen3:1.7b",
                         session_id="research-brief-x")
    for heading in ("# Research Brief: X", "## Summary", "## Key points",
                    "## Sources", "## Next steps"):
        assert heading in md
    assert "ollama / qwen3:1.7b" in md


def test_slugify():
    assert slugify("Cortensor & OpenMinion 101!") == "cortensor-openminion-101"
    assert slugify("   ") == "brief"


def test_prose_inline_next_steps_extracted():
    prose = (
        "Venus is the second planet from the Sun. Its atmosphere is thick "
        "and mostly carbon dioxide. The surface is hot enough to melt lead. "
        "Next steps: - Compare Venus with Earth - Check mission plans"
    )
    brief = parse_and_validate("Venus", prose, VENUS_OBSERVED)
    assert len(brief.next_steps) == 2

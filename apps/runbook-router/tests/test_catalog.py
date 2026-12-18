"""Runbook loading: front matter, headings, markers, ids."""

from __future__ import annotations

from pathlib import Path

import pytest

from runbook_router.catalog import (
    CatalogError,
    Document,
    load_document,
    load_runbooks,
    parse_front_matter,
    runbook_set,
    slugify_skill_id,
    split_sections,
)


def test_front_matter_is_parsed(document):
    assert document.front["version"] == 1
    assert document.description.startswith("Test runbook")
    assert document.tags == ["payments", "webhook"]


def test_markers_are_detected(document):
    assert document.marker_start == "<!--marker:RBTESTS-->"
    assert document.marker_end == "<!--marker:RBTESTE-->"


def test_sections_keep_exact_headings(document):
    headings = document.headings
    assert headings == ["Summary", "Triage (first 5 minutes)", "Replay"]


def test_section_body_excludes_the_next_heading(document):
    triage = document.section("Triage (first 5 minutes)")
    assert triage is not None
    assert "payments_webhook_http_5xx_ratio" in triage.text
    assert "Replay only after" not in triage.text


def test_heading_lookup_is_case_and_space_insensitive(document):
    assert document.section("  triage   (FIRST 5 minutes) ") is not None


def test_content_hash_is_stable(document):
    again = load_document(document.path)
    assert again.sha256 == document.sha256
    assert again.version == document.sha256[:16]


def test_slug_matches_sdk_convention():
    assert slugify_skill_id("rb-01-payment-webhook-500") == "rb_01_payment_webhook_500"
    assert slugify_skill_id("Already_Slug") == "already_slug"
    assert slugify_skill_id("...") == "skill"


def test_duplicate_skill_ids_are_rejected(tmp_path: Path):
    (tmp_path / "a.md").write_text("---\nname: same\n---\n## Summary\n\nx\n", encoding="utf-8")
    (tmp_path / "b.md").write_text("---\nname: same\n---\n## Summary\n\ny\n", encoding="utf-8")
    with pytest.raises(CatalogError):
        load_runbooks(tmp_path)


def test_missing_directory_is_an_error(tmp_path: Path):
    with pytest.raises(CatalogError):
        load_runbooks(tmp_path / "nope")


def test_runbook_set_selects_by_name_and_stem(documents):
    picked = runbook_set(documents, ["rb-test-webhook"])
    assert [item.name for item in picked] == ["rb-test-webhook"]
    with pytest.raises(CatalogError):
        runbook_set(documents, ["not-a-runbook"])


def test_front_matter_without_block_is_empty():
    front, body = parse_front_matter("## Summary\n\nhello\n")
    assert front == {}
    assert body.startswith("## Summary")


def test_split_sections_ignores_headings_inside_front_matter():
    text = "---\nname: x\n---\n\n## One\n\na\n\n## Two\n\nb\n"
    assert [section.heading for section in split_sections(text)] == ["One", "Two"]


def test_document_description_defaults_to_empty():
    document = Document(skill_id="x", name="x", path="x.md", text="## Summary\n\nhi\n")
    assert document.description == ""
    assert document.tags == []
    assert document.keywords == []

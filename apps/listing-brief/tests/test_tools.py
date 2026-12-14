from __future__ import annotations

import json
from pathlib import Path

import pytest

from listingbrief.paths import PathNotAllowed, resolve_under_root
from listingbrief.tools import (
    extract_fields,
    extract_fields_from_text,
    flag_entry_blockers,
    flag_entry_blockers_from_text,
    list_listings,
    read_listing,
    required_sections_present,
    set_root,
)

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "listings"


@pytest.fixture(autouse=True)
def _root():
    set_root(FIXTURES)


def test_list_listings_finds_fixture_notes():
    payload = json.loads(list_listings())
    assert "cortensor-hackathon-5.md" in payload["files"]
    assert "region-locked-sample.md" in payload["files"]


def test_read_listing_returns_title_line():
    payload = json.loads(read_listing("cortensor-hackathon-5.md"))
    assert payload["text"].startswith("# Cortensor Hackathon #5")


def test_read_listing_rejects_escape():
    payload = json.loads(read_listing("../README.md"))
    assert payload["error"] == "path_not_allowed"


def test_read_listing_missing_file():
    payload = json.loads(read_listing("nope.md"))
    assert payload["error"] == "not_found"


def test_path_based_tools_reject_escape():
    assert json.loads(extract_fields("../README.md"))["error"] == "path_not_allowed"
    assert json.loads(flag_entry_blockers("../../etc/passwd"))["error"] == "path_not_allowed"


def test_extract_fields_tool_takes_a_path():
    fields = json.loads(extract_fields("cortensor-hackathon-5.md"))
    assert fields["title"] == "Cortensor Hackathon #5"
    assert fields["official_link"] == "https://dorahacks.io/hackathon/2418"


def test_flag_entry_blockers_tool_takes_a_path():
    flags = json.loads(flag_entry_blockers("region-locked-sample.md"))["blocker_flags"]
    assert "region_lock" in flags


def test_resolve_under_root_rejects_parent():
    with pytest.raises(PathNotAllowed):
        resolve_under_root(FIXTURES, "../README.md")


def test_extract_fields_on_cortensor_note():
    text = (FIXTURES / "cortensor-hackathon-5.md").read_text(encoding="utf-8")
    fields = extract_fields_from_text(text)
    assert fields["title"] == "Cortensor Hackathon #5"
    assert fields["official_link"] == "https://dorahacks.io/hackathon/2418"
    assert "19 Dec 2026" in fields["deadline_note"]
    assert "1,150 USD" in fields["prize_note"]
    assert any("Building Blocks Tested" in item for item in fields["deliverables"])
    assert required_sections_present(text, fields) == []


def test_region_sample_flags_lock_and_published_post():
    text = (FIXTURES / "region-locked-sample.md").read_text(encoding="utf-8")
    flags = flag_entry_blockers_from_text(text)
    assert "region_lock" in flags
    assert "published_post_required" in flags


def test_cortensor_note_has_no_hard_blockers():
    text = (FIXTURES / "cortensor-hackathon-5.md").read_text(encoding="utf-8")
    assert flag_entry_blockers_from_text(text) == []


def test_negated_notes_are_not_blockers():
    text = "Virtual event, no region lock stated.\nDiscord is not listed in the eligibility bullets."
    assert flag_entry_blockers_from_text(text) == []


def test_absolute_path_is_reduced_to_a_file_name_inside_the_root():
    fields = json.loads(extract_fields("/made/up/dir/cortensor-hackathon-5.md"))
    assert fields["title"] == "Cortensor Hackathon #5"
    assert json.loads(read_listing("/etc/passwd"))["error"] == "not_found"


def test_submit_brief_rejects_empty_title_and_derives_flags():
    from listingbrief.tools import reset_submissions, submit_brief, submitted_briefs

    reset_submissions()
    rejected = json.loads(submit_brief("", "", "", "", [], [], ""))
    assert rejected["status"] == "rejected"
    assert submitted_briefs() == []
    ok = json.loads(submit_brief("T", "https://x.example", "d", "p", ["a"], [], "s"))
    assert ok["status"] == "accepted"
    brief = submitted_briefs()[-1]
    assert brief.missing_sections == [] and brief.no_intake_blockers is True
    reset_submissions()
    submit_brief("T", "", "d", "p", ["a"], ["region_lock"], "s")
    brief = submitted_briefs()[-1]
    assert brief.missing_sections == ["official_link"] and brief.no_intake_blockers is False
    reset_submissions()


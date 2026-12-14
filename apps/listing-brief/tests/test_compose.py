from __future__ import annotations

from pathlib import Path

from listingbrief.compose import compare_with_reference, compose_brief

FIXTURES = Path(__file__).resolve().parents[1] / "fixtures" / "listings"


def test_compose_cortensor_is_ready():
    brief = compose_brief("cortensor-hackathon-5.md", root=FIXTURES)
    assert brief.title == "Cortensor Hackathon #5"
    assert brief.official_link == "https://dorahacks.io/hackathon/2418"
    assert brief.blocker_flags == []
    assert brief.missing_sections == []
    assert brief.no_intake_blockers is True
    assert "No intake blockers flagged." in brief.summary


def test_compose_region_sample_is_not_ready():
    brief = compose_brief("region-locked-sample.md", root=FIXTURES)
    assert brief.no_intake_blockers is False
    assert "region_lock" in brief.blocker_flags
    assert "published_post_required" in brief.blocker_flags


def test_compare_identical_briefs_all_match():
    ref = compose_brief("cortensor-hackathon-5.md", root=FIXTURES)
    result = compare_with_reference(ref.model_copy(), ref)
    assert result["all_match"] is True
    assert result["fields_matching"] == result["fields_compared"]
    assert result["mismatches"] == {}


def test_compare_reports_each_wrong_field():
    ref = compose_brief("cortensor-hackathon-5.md", root=FIXTURES)
    wrong = ref.model_copy(
        update={
            "deadline_note": "18 Dec 2026",
            "blocker_flags": ["region_lock"],
            "deliverables": ref.deliverables[:-1],
            "summary": "free text is not compared",
        }
    )
    result = compare_with_reference(wrong, ref)
    assert result["all_match"] is False
    assert set(result["mismatches"]) == {"deadline_note", "blocker_flags", "deliverables"}
    assert result["mismatches"]["deadline_note"]["reference"].startswith("19 Dec 2026")


def test_compare_ignores_whitespace_and_list_order():
    ref = compose_brief("cortensor-hackathon-5.md", root=FIXTURES)
    shuffled = ref.model_copy(
        update={
            "title": "  " + ref.title + " ",
            "deliverables": list(reversed(ref.deliverables)),
        }
    )
    assert compare_with_reference(shuffled, ref)["all_match"] is True

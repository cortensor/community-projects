"""Capsule rendering and the truncation it records."""

from __future__ import annotations

from runbook_router.capsule import render_bundle, render_capsule


def test_small_runbook_is_not_truncated(document):
    capsule = render_capsule(document, max_chars=6000)
    assert capsule.truncated is False
    assert capsule.marker_start_present is True
    assert capsule.marker_end_present is True
    assert f'skill_id="{document.skill_id}"' in capsule.text
    assert f'version="{document.version}"' in capsule.text


def test_capsule_carries_front_matter_out(document):
    capsule = render_capsule(document, max_chars=6000)
    assert "description:" not in capsule.text
    assert "## Triage (first 5 minutes)" in capsule.text


def test_tight_budget_truncates_and_reports_it(document):
    capsule = render_capsule(document, max_chars=300)
    assert capsule.truncated is True
    assert capsule.chars_included <= 420
    assert capsule.omission > 0
    assert capsule.marker_end_present is False


def test_heading_limited_capsule(document):
    capsule = render_capsule(document, max_chars=6000, heading="Replay")
    assert "Replay only after" in capsule.text
    assert "payments_webhook_http_5xx_ratio" not in capsule.text


def test_bundle_keeps_order_and_reports_truncation(documents):
    bundle = render_bundle(documents, max_chars_per_skill=260)
    assert [capsule.skill_id for capsule in bundle.capsules] == [document.skill_id for document in documents]
    assert bundle.truncated_skills
    assert bundle.summary()["truncated"] == bundle.truncated_skills


def test_bundle_total_budget_stops_adding_skills(documents):
    bundle = render_bundle(documents, max_chars_per_skill=6000, max_total_chars=320)
    assert len(bundle.capsules) == 1

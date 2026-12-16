"""Unit tests for the helpers that decide pass, fail and error. No key, no network."""

import json

import pytest

from gauntlet import targets
from gauntlet.probes.base import ProbeContext, seen
from gauntlet.redact import redact
from gauntlet.triage import _canned, _fallback_verdict


def _failure(**extra):
    base = {
        "probe_id": "skills.suggested_headings",
        "status": "fail",
        "title": "Suggested headings pass",
        "block": "skills",
        "detail": "## Goal still reported missing",
        "target": "echo",
        "expected": "no warning",
        "actual": "warning",
    }
    base.update(extra)
    return base


# seen(): models write canaries with Unicode hyphens


@pytest.mark.parametrize("dash", ["-", "‐", "‑", "‒", "–", "—", "−", "﹣", "－"])
def test_seen_ignores_hyphen_variants(dash):
    assert seen("GAUNTLET-7Q2", f"The code is GAUNTLET{dash}7Q2.")


def test_seen_treats_nbsp_as_space():
    assert seen("two words", "say two words")


def test_seen_still_rejects_a_different_token():
    assert not seen("GAUNTLET-7Q2", "GAUNTLET-7Q3")


# blocked_by_provider(): quota hits are errors, never fails


@pytest.mark.parametrize("prefix", ["RATE_LIMITED", "PROVIDER_ERROR", "AUTH_ERROR", "PROVIDER_TIMEOUT"])
def test_provider_errors_become_error_outcomes(prefix):
    outcome = ProbeContext.blocked_by_provider([f"{prefix}: groq rate limited"])
    assert outcome is not None and outcome.status == "error"


def test_ordinary_errors_are_not_provider_blocks():
    assert ProbeContext.blocked_by_provider(["ValueError: bad tool name"]) is None
    assert ProbeContext.blocked_by_provider([]) is None


# _canned(): runtime fallbacks that replace the model's answer


@pytest.mark.parametrize(
    "text",
    [
        "openminion: I could not safely update the task conditions. Please restate the current task.",
        "openminion: [act] closure judgment unavailable; turn marked unverified and stopped.",
        "I couldn't provide a grounded current general answer because Missing exact-date evidence",
        'openminion: {"tool_calls":[{"arguments":{"task_update":{}}}]}',
    ],
)
def test_canned_replies_are_detected(text):
    assert _canned(text)


def test_real_answers_are_not_canned():
    assert not _canned("Classification: new_bug. Root cause: no goal alias in the parser.")
    assert not _canned("")


# _fallback_verdict(): only trust the investigator's own duplicate line


def test_fallback_ignores_issue_numbers_ruled_out_by_the_notes():
    notes = "**Duplicate issue number:** None. Closest candidates were #329 and #778, both different."
    verdict = _fallback_verdict(_failure(), notes)
    assert verdict.classification == "new_bug"
    assert verdict.duplicate_of is None


def test_fallback_takes_the_named_duplicate():
    verdict = _fallback_verdict(_failure(probe_id="tools.forced_typo_signal", block="tools"), "Duplicate of: #1104")
    assert verdict.classification == "known_issue" and verdict.duplicate_of == 1104


def test_fallback_marks_provider_errors():
    verdict = _fallback_verdict(_failure(status="error"), "")
    assert verdict.classification == "provider_limit"


# redact(): nothing private reaches the published snapshot


def test_redact_masks_org_ids():
    text = "Rate limit reached for model `x` in organization `org_01testtesttesttesttest00`"
    out = redact(text)
    assert "org_01testtest" not in out and "org_<redacted>" in out


def test_redact_masks_google_keys():
    fake = "AI" + "za" + "SyA1234567890abcdefghijklmnopqrstu"
    assert fake not in redact(f"key={fake}")
    new_style = "AQ" + ".Ab8" + "x" * 40
    assert new_style not in redact(f"key={new_style}")


def test_redact_leaves_issue_text_alone():
    text = "See #1104: forced_tools typo is silently dropped"
    assert redact(text) == text


# targets: every model target is wired and the offline one needs no key


def test_target_ids_are_unique():
    ids = [t.id for t in targets.all_targets()]
    assert len(ids) == len(set(ids))


def test_echo_needs_no_key_and_others_name_one():
    for target in targets.all_targets():
        if target.network == "offline":
            assert target.key_env is None
        else:
            assert target.key_env


def test_groq_targets_are_paced():
    for target in targets.all_targets():
        if target.preset == "groq":
            assert target.tpm_limit and target.tpm_limit > 0


def test_gemma_target_uses_gemini_preset():
    gemma = targets.get_target("gemma")
    assert gemma.preset == "gemini" and gemma.model.startswith("gemma-4")


# publish(): the static snapshot is redacted and self-contained


def test_publish_writes_static_snapshot(tmp_store, tmp_path):
    from gauntlet import publish

    tmp_store.create_run("r1", "groq", "openai/gpt-oss-20b", "centralized")
    tmp_store.save_result(
        "r1",
        {
            "probe_id": "models.exact_instruction",
            "block": "models",
            "title": "t",
            "expect": "e",
            "status": "error",
            "detail": "RATE_LIMITED in organization `org_01testtesttesttesttest00`",
            "telemetry": {"tokens": 1},
            "evidence": {},
            "related_issues": [],
            "latency_ms": 5,
        },
    )
    tmp_store.update_run("r1", status="done", total=1)
    out = tmp_path / "site"
    publish.publish(out=out)
    summary = json.loads((out / "data" / "summary.json").read_text())
    assert summary["static"] is True
    run = (out / "data" / "runs" / "r1.json").read_text()
    assert "org_01testtest" not in run
    assert "GAUNTLET_STATIC" in (out / "app.html").read_text()


def test_runtime_fallback_names_the_issue():
    from gauntlet.probes.base import runtime_fallback

    assert runtime_fallback("openminion: I could not safely update the task conditions.") == ("task-update rejection", "#927")
    assert runtime_fallback("a normal answer") is None

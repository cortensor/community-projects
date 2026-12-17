"""Tests for deterministic date extraction, Unicode span mapping, and grounding."""

from __future__ import annotations

from datetime import date

from promise_ledger.dates import date_candidates, has_temporal_expr, prior_dates_after_from
from promise_ledger.grounding import check_op_grounding, check_op_grounding_with_span
from promise_ledger.models import CommitmentOp, Note
from promise_ledger.spans import enclosing_line, locate_quote_span


def test_date_candidates_positive_formats_and_window() -> None:
    meeting = date(2026, 12, 1)  # Tuesday

    assert date(2026, 12, 18) in date_candidates("ship by 2026-12-18", meeting)
    assert date(2026, 12, 18) in date_candidates("finish before Dec 18 release", meeting)
    assert date(2026, 12, 18) in date_candidates("deadline 18 December confirmed", meeting)
    assert date(2026, 12, 18) in date_candidates("target 12/18 or 18/12", meeting)
    assert date(2026, 12, 4) in date_candidates("this Friday sync", meeting)
    assert date(2026, 12, 11) in date_candidates("next Friday rollout", meeting)
    assert date(2026, 12, 1) in date_candidates("close out today", meeting)
    assert date(2026, 12, 2) in date_candidates("publish tomorrow morning", meeting)
    assert date(2026, 12, 4) in date_candidates("lock EOW", meeting)
    assert date(2026, 12, 31) in date_candidates("deliver by EOM", meeting)
    assert date(2026, 12, 4) in date_candidates("ship in 3 days", meeting)
    assert date(2026, 12, 15) in date_candidates("audit in 2 weeks", meeting)


def test_date_candidates_rejects_version_and_non_date_tokens() -> None:
    meeting = date(2026, 12, 15)
    for bait in ("v2.4 release", "W51 sync", "48h soak", "12% latency", "ticket c-01"):
        assert date_candidates(bait, meeting) == set()
        assert has_temporal_expr(bait) is False


def test_prior_dates_after_from_separates_old_and_new() -> None:
    meeting = date(2026, 12, 1)
    prior, target = prior_dates_after_from(
        "release-lead moved freeze from 2026-12-11 to 2026-12-18 after review",
        meeting,
    )
    assert prior == {date(2026, 12, 11)}
    assert target == {date(2026, 12, 18)}


def test_locate_quote_span_handles_unicode_crlf_and_punct() -> None:
    note_raw = (
        "# Sync\r\n"
        "- release-lead noted “Cafe\u0301\u200b Gro\u00dfe” freeze — due Dec 18.\r\n"
    )
    quote = 'release-lead noted "Caf\u00e9 Grosse" freeze - due Dec 18.'
    span = locate_quote_span(quote, note_raw)
    assert span is not None
    start, end = span
    matched = note_raw[start:end]
    assert "Cafe\u0301" in matched
    assert "Dec 18." in matched
    assert "release-lead noted" in enclosing_line(note_raw, span)


def test_grounding_reasons_and_line_scoped_fallback() -> None:
    note = Note(
        note_id="2026-W51",
        meeting_date=date(2026, 12, 15),
        sha256="0" * 64,
        text=(
            "- too short\n"
            "- docs-lead will finalize v2.4 schema draft cleanly.\n"
            "- release-lead moved API freeze from 2026-12-11 to 2026-12-18.\n"
            "- infra-lead confirmed TLS check by Friday Dec 18 (EOW)."
        ),
    )

    ok_short, reason_short = check_op_grounding(
        CommitmentOp(
            op="new",
            subject="Short",
            owner_role="owner",
            due=date(2026, 12, 18),
            source_quote="too short",
        ),
        note,
    )
    assert not ok_short
    assert reason_short == "quote_too_short"

    ok_missing, reason_missing = check_op_grounding(
        CommitmentOp(
            op="new",
            subject="Missing",
            owner_role="owner",
            due=date(2026, 12, 18),
            source_quote="completely fabricated quote not present anywhere",
        ),
        note,
    )
    assert not ok_missing
    assert reason_missing == "quote_not_in_note"

    ok_prior, reason_prior = check_op_grounding(
        CommitmentOp(
            op="move",
            commitment_ref="c-01",
            subject="API freeze",
            owner_role="release-lead",
            due=date(2026, 12, 11),
            source_quote="release-lead moved API freeze from 2026-12-11 to 2026-12-18.",
        ),
        note,
    )
    assert not ok_prior
    assert reason_prior == "due_is_prior_date"

    ok_contra, reason_contra = check_op_grounding(
        CommitmentOp(
            op="move",
            commitment_ref="c-01",
            subject="API freeze",
            owner_role="release-lead",
            due=date(2026, 12, 25),
            source_quote="release-lead moved API freeze from 2026-12-11 to 2026-12-18.",
        ),
        note,
    )
    assert not ok_contra
    assert reason_contra == "due_contradicts_quote"

    ok_unres, reason_unres = check_op_grounding(
        CommitmentOp(
            op="new",
            subject="TLS check",
            owner_role="infra-lead",
            due=date(2026, 12, 19),
            source_quote="infra-lead confirmed TLS check",
        ),
        note,
    )
    assert not ok_unres
    assert reason_unres == "due_unverified"

    ok_unv, reason_unv = check_op_grounding(
        CommitmentOp(
            op="new",
            subject="Finalize v2.4",
            owner_role="docs-lead",
            due=date(2026, 12, 20),
            source_quote="docs-lead will finalize v2.4 schema draft cleanly.",
        ),
        note,
    )
    assert not ok_unv
    assert reason_unv == "due_unverified"

    ok_line, reason_line, span_line = check_op_grounding_with_span(
        CommitmentOp(
            op="new",
            subject="TLS check",
            owner_role="infra-lead",
            due=date(2026, 12, 18),
            source_quote="infra-lead confirmed TLS check",
        ),
        note,
    )
    assert ok_line
    assert reason_line == "grounded_in_line"
    assert span_line is not None


def test_grounding_allows_done_with_prior_due_and_blocks_fake_done_quote() -> None:
    note = Note(
        note_id="2026-W49",
        meeting_date=date(2026, 12, 1),
        sha256="1" * 64,
        text=(
            "- qa-lead completed load-test baseline on 2026-12-01 and archived the latency traces."
        ),
    )
    ok_done, reason_done = check_op_grounding(
        CommitmentOp(
            op="done",
            commitment_ref="c-04",
            subject="Complete load-test baseline",
            owner_role="qa-lead",
            due=date(2026, 12, 8),
            source_quote=(
                "- qa-lead completed load-test baseline on 2026-12-01 and "
                "archived the latency traces."
            ),
        ),
        note,
    )
    assert ok_done
    assert reason_done == "grounded"

    bad_done, bad_reason = check_op_grounding(
        CommitmentOp(
            op="done",
            commitment_ref="c-04",
            subject="Complete load-test baseline",
            owner_role="qa-lead",
            due=date(2026, 12, 8),
            source_quote="fabricated completion sentence never in note",
        ),
        note,
    )
    assert not bad_done
    assert bad_reason == "quote_not_in_note"

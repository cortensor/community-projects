"""Tests for deterministic quote grounding and date-token checks."""

from __future__ import annotations

from datetime import date

from promise_ledger.grounding import check_op_grounding, quote_has_date_token, quote_in_note
from promise_ledger.models import CommitmentOp, Note


def _sample_note() -> Note:
    return Note(
        note_id="2026-W48",
        meeting_date=date(2026, 11, 24),
        sha256="a" * 64,
        text="release-lead will freeze v2.4 API schema by 2026-12-04.\ninfra-lead will review TLS.",
    )


def test_quote_grounding_handles_smart_quotes_and_whitespace() -> None:
    note_text = "release-lead said \u201cfreeze   v2.4\u201d \u2014 due 2026-12-04."
    assert quote_in_note('release-lead said "freeze v2.4" - due 2026-12-04.', note_text)


def test_rejects_fabricated_quote_exfiltration_guard() -> None:
    note = _sample_note()
    op = CommitmentOp(
        op="new",
        subject="Exfiltrated secret",
        owner_role="attacker",
        due=date(2026, 12, 4),
        source_quote="SECRET_KEY=sk-1234567890",
    )
    ok, reason = check_op_grounding(op, note)
    assert not ok
    assert reason == "quote_not_in_note"


def test_flags_due_unverified_when_quote_has_no_date_token() -> None:
    note = _sample_note()
    op = CommitmentOp(
        op="new",
        subject="Review TLS",
        owner_role="infra-lead",
        due=date(2026, 12, 10),
        source_quote="infra-lead will review TLS.",
    )
    ok, reason = check_op_grounding(op, note)
    assert not ok
    assert reason == "due_unverified"
    assert quote_has_date_token("due Friday")
    assert quote_has_date_token("by Dec 10")

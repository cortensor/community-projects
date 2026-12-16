"""Deterministic quote grounding and date-candidate checks. Zero OpenMinion imports."""

from __future__ import annotations

from datetime import date

from promise_ledger.dates import date_candidates, has_temporal_expr, prior_dates_after_from
from promise_ledger.models import CommitmentOp, Note
from promise_ledger.spans import enclosing_line, locate_quote_span, normalize_with_map

_DEFAULT_REF_DATE = date(2026, 12, 16)
MIN_QUOTE_WORDS = 3
MIN_QUOTE_CHARS = 15


def normalize_for_grounding(text: str) -> str:
    """Normalize text for deterministic substring grounding (strips Cf zero-width chars)."""
    norm, _ = normalize_with_map(text)
    return norm


def quote_in_note(quote: str, note_text: str) -> bool:
    """Return True iff the normalized non-empty quote appears verbatim in the note."""
    return locate_quote_span(quote, note_text) is not None


def quote_has_date_token(quote: str, meeting_date: date | None = None) -> bool:
    """Return True iff the quote contains an explicit date expression or temporal phrase."""
    ref = meeting_date or _DEFAULT_REF_DATE
    return bool(date_candidates(quote, ref)) or has_temporal_expr(quote)


def check_op_grounding_with_span(
    op: CommitmentOp,
    note: Note,
) -> tuple[bool, str, tuple[int, int] | None]:
    """Validate quote presence, length, and due-date grounding; also return original span."""
    span = locate_quote_span(op.source_quote, note.text)
    if span is None:
        return False, "quote_not_in_note", None

    norm_quote = normalize_for_grounding(op.source_quote)
    words = [w for w in norm_quote.split(" ") if w]
    if len(words) < MIN_QUOTE_WORDS or len(norm_quote) < MIN_QUOTE_CHARS:
        return False, "quote_too_short", span

    if op.due is None or op.op in {"done", "drop"}:
        return True, "grounded", span

    q_dates = date_candidates(op.source_quote, note.meeting_date)
    if op.due in q_dates:
        if op.op == "move":
            from_dates, target_dates = prior_dates_after_from(op.source_quote, note.meeting_date)
            if op.due in from_dates and any(d != op.due for d in target_dates):
                return False, "due_is_prior_date", span
        return True, "grounded", span

    line = enclosing_line(note.text, span)
    line_dates = date_candidates(line, note.meeting_date)
    if op.due in line_dates:
        return True, "grounded_in_line", span

    if q_dates:
        return False, "due_contradicts_quote", span

    if has_temporal_expr(op.source_quote):
        return False, "due_unresolvable", span

    return False, "due_unverified", span


def check_op_grounding(op: CommitmentOp, note: Note) -> tuple[bool, str]:
    """Validate that an op is grounded verbatim in the note text and date-consistent."""
    ok, reason, _ = check_op_grounding_with_span(op, note)
    return ok, reason

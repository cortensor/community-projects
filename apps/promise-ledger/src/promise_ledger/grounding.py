"""Deterministic quote grounding and date-token checks. Zero OpenMinion imports."""

from __future__ import annotations

import re
import unicodedata

from promise_ledger.models import CommitmentOp, Note

_QUOTE_TRANSLATION = str.maketrans(
    {
        "\u2018": "'",
        "\u2019": "'",
        "\u201c": '"',
        "\u201d": '"',
        "\u2013": "-",
        "\u2014": "-",
        "\u2212": "-",
        "\u00a0": " ",
    }
)

_WHITESPACE_RE = re.compile(r"\s+")
_DATE_TOKEN_RE = re.compile(
    r"(?:\d|"
    r"\b(?:jan|feb|mar|apr|may|jun|jul|aug|sep|sept|oct|nov|dec|"
    r"january|february|march|april|june|july|august|september|october|november|december|"
    r"mon|tue|tues|wed|thu|thur|thurs|fri|sat|sun|"
    r"monday|tuesday|wednesday|thursday|friday|saturday|sunday)\b)",
    re.IGNORECASE,
)


def normalize_for_grounding(text: str) -> str:
    """Normalize text for deterministic substring grounding."""
    nfc = unicodedata.normalize("NFC", text.replace("\r\n", "\n").replace("\r", "\n"))
    translated = nfc.translate(_QUOTE_TRANSLATION).casefold()
    return _WHITESPACE_RE.sub(" ", translated).strip()


def quote_in_note(quote: str, note_text: str) -> bool:
    """Return True iff the normalized non-empty quote appears verbatim in the note."""
    norm_quote = normalize_for_grounding(quote)
    if not norm_quote:
        return False
    return norm_quote in normalize_for_grounding(note_text)


def quote_has_date_token(quote: str) -> bool:
    """Return True iff the quote contains a digit, month name, or weekday token."""
    return bool(_DATE_TOKEN_RE.search(quote))


def check_op_grounding(op: CommitmentOp, note: Note) -> tuple[bool, str]:
    """Validate that an op is grounded verbatim in the note text.

    This also serves as an exfiltration guard: text not present in the note
    cannot enter the ledger.
    """
    if not quote_in_note(op.source_quote, note.text):
        return False, "quote_not_in_note"
    if op.due is not None and not quote_has_date_token(op.source_quote):
        return False, "due_unverified"
    return True, "grounded"

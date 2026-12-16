"""Tests for pure note loading and normalization."""

from __future__ import annotations

from datetime import date
from pathlib import Path

import pytest

from promise_ledger.notes import NoteFormatError, load_note, load_notes_from_dir


def test_load_note_normalizes_crlf_and_nfc(spaced_tmp_dir: Path) -> None:
    path = spaced_tmp_dir / "w1.md"
    raw = (
        "---\r\nnote_id: 2026-W48\r\nmeeting_date: 2026-11-24\r\n---\r\n\r\n"
        "Cafe\u0301 freeze by 2026-12-04.\r\n"
    )
    path.write_bytes(raw.encode("utf-8"))

    note = load_note(path)
    assert note.note_id == "2026-W48"
    assert note.meeting_date == date(2026, 11, 24)
    assert "\r" not in note.text
    assert "Caf\u00e9" in note.text


def test_load_note_rejects_missing_meeting_date(spaced_tmp_dir: Path) -> None:
    path = spaced_tmp_dir / "bad.md"
    path.write_text("---\nnote_id: 2026-W48\n---\nBody\n", encoding="utf-8")

    with pytest.raises(NoteFormatError, match="meeting_date"):
        load_note(path)


def test_load_notes_from_corpus_ordered_by_meeting_date() -> None:
    corpus = Path(__file__).resolve().parents[1] / "examples" / "corpus"
    notes = load_notes_from_dir(corpus)
    assert [n.note_id for n in notes] == ["2026-W48", "2026-W49", "2026-W50", "2026-W51"]
    assert any("not found" in n.text.lower() for n in notes)

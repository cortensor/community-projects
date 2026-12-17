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


def test_parse_note_text_bom_matches_non_bom_sha256(spaced_tmp_dir: Path) -> None:
    from promise_ledger.notes import parse_note_text

    clean = "---\nnote_id: 2026-W52\nmeeting_date: 2026-12-22\n---\n\n- qa-lead checked logs.\n"
    bom = ("\ufeff" + clean).encode("utf-8")
    p_clean = spaced_tmp_dir / "clean.md"
    p_bom = spaced_tmp_dir / "bom.md"
    p_clean.write_text(clean, encoding="utf-8")
    p_bom.write_bytes(bom)

    assert load_note(p_bom).sha256 == load_note(p_clean).sha256
    assert parse_note_text(clean, default_id="2026-W52").sha256 == load_note(p_clean).sha256


def test_load_note_rejects_oversized_invalid_utf8_and_duplicate_id(spaced_tmp_dir: Path) -> None:
    from promise_ledger.notes import MAX_NOTE_BYTES

    bad_utf8 = spaced_tmp_dir / "binary.md"
    bad_utf8.write_bytes(b"\xff\xfe\xfd")
    with pytest.raises(NoteFormatError) as exc_utf8:
        load_note(bad_utf8)
    assert "binary.md" in str(exc_utf8.value)
    assert str(spaced_tmp_dir) not in str(exc_utf8.value)

    big = spaced_tmp_dir / "big.md"
    header = "---\nnote_id: 2026-W52\nmeeting_date: 2026-12-22\n---\n"
    big.write_bytes(header.encode("utf-8") + b"a" * (MAX_NOTE_BYTES + 10))
    with pytest.raises(NoteFormatError, match="limit"):
        load_note(big)

    dup_dir = spaced_tmp_dir / "dups"
    dup_dir.mkdir()
    body = "---\nnote_id: 2026-W52\nmeeting_date: 2026-12-22\n---\nBody\n"
    (dup_dir / "a.md").write_text(body, encoding="utf-8")
    (dup_dir / "b.md").write_text(body, encoding="utf-8")
    with pytest.raises(NoteFormatError, match="duplicate note_id"):
        load_notes_from_dir(dup_dir)

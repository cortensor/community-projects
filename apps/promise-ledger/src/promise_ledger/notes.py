"""Pure note loading and normalization. Zero OpenMinion imports."""

from __future__ import annotations

import hashlib
import unicodedata
from datetime import date
from pathlib import Path

from promise_ledger.models import Note


class NoteFormatError(ValueError):
    """Raised when a meeting note lacks valid front matter or meeting_date."""


def normalize_newlines_and_nfc(raw: str) -> str:
    """Convert CRLF/CR to LF and normalize Unicode to NFC."""
    unified = raw.replace("\r\n", "\n").replace("\r", "\n")
    return unicodedata.normalize("NFC", unified)


def _parse_front_matter(text: str, source_name: str) -> tuple[dict[str, str], str]:
    lines = text.split("\n")
    if not lines or lines[0].strip() != "---":
        raise NoteFormatError(f"{source_name}: missing opening YAML front matter '---'")

    end_idx: int | None = None
    for idx in range(1, len(lines)):
        if lines[idx].strip() == "---":
            end_idx = idx
            break
    if end_idx is None:
        raise NoteFormatError(f"{source_name}: missing closing YAML front matter '---'")

    meta: dict[str, str] = {}
    for line in lines[1:end_idx]:
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if ":" not in stripped:
            raise NoteFormatError(f"{source_name}: invalid front matter line: {line!r}")
        key, value = stripped.split(":", 1)
        meta[key.strip()] = value.strip().strip('"').strip("'")

    body = "\n".join(lines[end_idx + 1 :]).strip()
    return meta, body


def load_note(path: Path) -> Note:
    """Read, normalize, and validate a single Markdown meeting note."""
    raw = path.read_text(encoding="utf-8")
    normalized = normalize_newlines_and_nfc(raw)
    meta, body = _parse_front_matter(normalized, path.name)

    raw_date = meta.get("meeting_date", "").strip()
    if not raw_date:
        raise NoteFormatError(f"{path.name}: front matter must include 'meeting_date'")
    try:
        meeting_date = date.fromisoformat(raw_date)
    except ValueError as exc:
        raise NoteFormatError(
            f"{path.name}: invalid ISO meeting_date {raw_date!r}"
        ) from exc

    note_id = meta.get("note_id", "").strip() or path.stem
    sha256 = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return Note(
        note_id=note_id,
        meeting_date=meeting_date,
        sha256=sha256,
        text=body,
    )


def load_notes_from_dir(directory: Path) -> list[Note]:
    """Load all Markdown notes in a directory ordered by (meeting_date, note_id)."""
    if not directory.is_dir():
        raise NoteFormatError(f"Notes directory does not exist: {directory}")
    notes = [load_note(path) for path in sorted(directory.glob("*.md"))]
    notes.sort(key=lambda item: (item.meeting_date, item.note_id))
    return notes

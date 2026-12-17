"""Pure note loading, validation, and on-disk integrity checks. Zero OpenMinion imports."""

from __future__ import annotations

import hashlib
import re
import unicodedata
from datetime import date
from pathlib import Path

from promise_ledger.models import Note

MAX_NOTE_BYTES = 256 * 1024
NOTE_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,39}$")


class NoteFormatError(ValueError):
    """Raised when a meeting note lacks valid front matter, size bounds, or meeting_date."""


def normalize_newlines_and_nfc(raw: str) -> str:
    """Strip UTF-8 BOM, convert CRLF/CR to LF, and normalize Unicode to NFC."""
    stripped = raw.removeprefix("\ufeff")
    unified = stripped.replace("\r\n", "\n").replace("\r", "\n")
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


def parse_note_text(
    raw: str,
    *,
    source_name: str = "note.md",
    default_id: str | None = None,
) -> Note:
    """Parse raw Markdown note text with BOM normalization and strict field checks."""
    encoded = raw.removeprefix("\ufeff").encode("utf-8")
    if len(encoded) > MAX_NOTE_BYTES:
        raise NoteFormatError(
            f"{source_name}: note exceeds {MAX_NOTE_BYTES} byte limit"
        )

    normalized = normalize_newlines_and_nfc(raw)
    meta, body = _parse_front_matter(normalized, source_name)

    raw_date = meta.get("meeting_date", "").strip()
    if not raw_date:
        raise NoteFormatError(f"{source_name}: front matter must include 'meeting_date'")
    try:
        meeting_date = date.fromisoformat(raw_date)
    except ValueError as exc:
        raise NoteFormatError(
            f"{source_name}: invalid ISO meeting_date {raw_date!r}"
        ) from exc

    fallback_stem = default_id or Path(source_name).stem
    note_id = meta.get("note_id", "").strip() or fallback_stem
    if not NOTE_ID_RE.match(note_id):
        raise NoteFormatError(
            f"{source_name}: invalid note_id {note_id!r}"
        )

    sha256 = hashlib.sha256(normalized.encode("utf-8")).hexdigest()
    return Note(
        note_id=note_id,
        meeting_date=meeting_date,
        sha256=sha256,
        text=body,
    )


def load_note(path: Path) -> Note:
    """Read, normalize, and validate a single Markdown meeting note."""
    name = path.name
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise NoteFormatError(f"{name}: unreadable note file") from exc
    if size > MAX_NOTE_BYTES:
        raise NoteFormatError(f"{name}: note exceeds {MAX_NOTE_BYTES} byte limit")
    try:
        raw = path.read_text(encoding="utf-8-sig")
    except UnicodeDecodeError as exc:
        raise NoteFormatError(f"{name}: invalid UTF-8 encoding") from exc
    return parse_note_text(raw, source_name=name, default_id=path.stem)


def load_notes_from_dir(directory: Path) -> list[Note]:
    """Load all Markdown notes in a directory ordered by (meeting_date, note_id)."""
    if not directory.is_dir():
        raise NoteFormatError(f"Notes directory does not exist: {directory.name}")
    notes: list[Note] = []
    seen_ids: set[str] = set()
    for path in sorted(directory.glob("*.md")):
        note = load_note(path)
        if note.note_id in seen_ids:
            raise NoteFormatError(
                f"{path.name}: duplicate note_id {note.note_id!r} in directory"
            )
        seen_ids.add(note.note_id)
        notes.append(note)
    notes.sort(key=lambda item: (item.meeting_date, item.note_id))
    return notes


def verify_note_on_disk(note_id: str, recorded_sha256: str, corpus_dir: Path) -> str:
    """Check whether a disk file matching note_id exists and still matches recorded_sha256."""
    if not corpus_dir.is_dir():
        return "missing"
    for path in sorted(corpus_dir.glob("*.md")):
        try:
            disk_note = load_note(path)
        except NoteFormatError:
            continue
        if disk_note.note_id == note_id:
            return "verified" if disk_note.sha256 == recorded_sha256 else "changed_on_disk"
    return "missing"

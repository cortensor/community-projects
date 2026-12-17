"""Persistent note memory for BriefForge.

Notes are plain JSON records on disk (``data/notes.json`` by default) so
findings survive across runs. This is the agent's long-term memory building
block: ``save_note`` writes evidence, ``recall_notes`` searches it.

The store is deliberately boring: a JSON list, append-only in practice,
scored by case-insensitive keyword overlap. No server, no embeddings.
"""

from __future__ import annotations

import json
import re
import time
from pathlib import Path

_WORD_RE = re.compile(r"[a-z0-9]+")


def _load(store_path: Path) -> list[dict]:
    if not store_path.exists():
        return []
    try:
        data = json.loads(store_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return []
    return data if isinstance(data, list) else []


def _save(store_path: Path, notes: list[dict]) -> None:
    store_path.parent.mkdir(parents=True, exist_ok=True)
    store_path.write_text(
        json.dumps(notes, ensure_ascii=False, indent=2), encoding="utf-8"
    )


def save_note(
    store_path: str | Path,
    title: str,
    content: str,
    source_url: str = "",
) -> dict:
    """Append one evidence note and return it."""
    path = Path(store_path)
    notes = _load(path)
    note = {
        "id": len(notes) + 1,
        "title": title.strip(),
        "content": content.strip(),
        "source_url": source_url.strip(),
        "created_at": int(time.time()),
    }
    notes.append(note)
    _save(path, notes)
    return note


def _score(query_words: set[str], text: str) -> int:
    words = set(_WORD_RE.findall(text.lower()))
    return len(query_words & words)


def recall_notes(
    store_path: str | Path, query: str, limit: int = 5
) -> list[dict]:
    """Return the notes whose title/content best match the query words."""
    query_words = set(_WORD_RE.findall(query.lower()))
    if not query_words:
        return []
    notes = _load(Path(store_path))
    scored = [
        (_score(query_words, f"{n.get('title', '')} {n.get('content', '')}"), n)
        for n in notes
    ]
    scored = [(s, n) for s, n in scored if s > 0]
    scored.sort(key=lambda pair: (-pair[0], -pair[1].get("id", 0)))
    return [n for _, n in scored[:limit]]


def list_notes(store_path: str | Path) -> list[dict]:
    """Return all notes, newest first."""
    notes = _load(Path(store_path))
    return sorted(notes, key=lambda n: n.get("id", 0), reverse=True)

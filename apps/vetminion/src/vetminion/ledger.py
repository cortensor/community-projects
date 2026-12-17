"""Durable vetting ledger (JSONL) — VetMinion's cross-run memory.

OpenMinion sessions already persist conversation state; the ledger is the
project-level record the agent consults before re-vetting a sponsor, so a
listing vetted last week is recognized instead of re-judged from scratch.
"""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path


def append_entry(path: Path, entry: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {"ts": datetime.now(timezone.utc).isoformat(), **entry}
    with path.open("a", encoding="utf-8") as fh:
        fh.write(json.dumps(record, ensure_ascii=False) + "\n")


def read_entries(path: Path) -> list[dict]:
    if not path.exists():
        return []
    out = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line:
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def recall(path: Path, needle: str) -> list[dict]:
    needle = needle.strip().lower()
    if not needle:
        return read_entries(path)[-5:]
    hits = []
    for entry in read_entries(path):
        hay = " ".join(
            str(entry.get(k, "")) for k in ("listing_title", "sponsor", "source")
        ).lower()
        if needle in hay:
            hits.append(entry)
    return hits[-5:]

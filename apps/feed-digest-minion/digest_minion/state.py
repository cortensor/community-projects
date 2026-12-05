"""Seen-item state for feed-digest-minion.

State is a small JSON document on disk::

    {
      "version": 1,
      "seen": {"<feed url>": ["<guid>", ...]},
      "last_run": "<iso timestamp>"
    }

The digest workflow is *incremental*: only items whose GUID has never been
seen are handed to the agent, and GUIDs are marked seen only after the run
completes (a digest was written, or the operator explicitly approved an
empty digest).  If a run crashes, nothing is marked and the next run simply
retries the same items -- no item is ever silently dropped.
"""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from datetime import datetime, timezone

MAX_GUIDS_PER_FEED = 2000


@dataclass
class SeenState:
    seen: dict[str, list[str]] = field(default_factory=dict)
    last_run: str = ""

    @classmethod
    def load(cls, path: str) -> "SeenState":
        if not os.path.exists(path):
            return cls()
        with open(path, encoding="utf-8") as handle:
            raw = json.load(handle)
        return cls(
            seen={str(k): [str(g) for g in v] for k, v in raw.get("seen", {}).items()},
            last_run=str(raw.get("last_run", "")),
        )

    def save(self, path: str) -> None:
        payload = {
            "version": 1,
            "seen": self.seen,
            "last_run": self.last_run,
        }
        directory = os.path.dirname(os.path.abspath(path))
        os.makedirs(directory, exist_ok=True)
        # Write-then-rename so a crash mid-save cannot corrupt the state file.
        fd, tmp_path = tempfile.mkstemp(dir=directory, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(payload, handle, indent=2, ensure_ascii=False)
            os.replace(tmp_path, path)
        except BaseException:
            if os.path.exists(tmp_path):
                os.unlink(tmp_path)
            raise

    def filter_new(self, feed_url: str, guids: list[str]) -> list[str]:
        known = set(self.seen.get(feed_url, []))
        return [g for g in guids if g not in known]

    def mark_seen(self, feed_url: str, guids: list[str]) -> None:
        known = self.seen.setdefault(feed_url, [])
        present = set(known)
        for guid in guids:
            if guid not in present:
                known.append(guid)
                present.add(guid)
        if len(known) > MAX_GUIDS_PER_FEED:
            del known[: len(known) - MAX_GUIDS_PER_FEED]

    def touch_run(self) -> None:
        self.last_run = datetime.now(timezone.utc).isoformat(timespec="seconds")

"""Application-owned state. OpenMinion IDs are stored beside it, never instead of it."""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

CATEGORIES = ("bill", "notice", "appointment", "receipt", "suspicious", "other")
READABLE_SUFFIXES = {".txt", ".md", ".eml"}


def sha256_of(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def sender_key(sender: str) -> str:
    match = re.search(r"[\w.+-]+@([\w.-]+)", sender)
    if match:
        return match.group(1).lower()
    return re.sub(r"[^a-z0-9]+", " ", sender.lower()).strip()


def normalize_category(raw: str | None) -> str:
    value = str(raw or "").strip().lower()
    if value in CATEGORIES:
        return value
    for category in CATEGORIES:
        if category in value:
            return category
    return "other"


class Ledger:
    """One JSON file per workspace: documents by hash, senders by key, runs."""

    def __init__(self, workspace: Path) -> None:
        self.workspace = workspace
        self.path = workspace / ".paperclerk" / "ledger.json"
        self.data: dict[str, Any] = {"documents": {}, "senders": {}, "runs": []}
        if self.path.exists():
            self.data = json.loads(self.path.read_text(encoding="utf-8"))

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        text = json.dumps(self.data, indent=2, ensure_ascii=False)
        self.path.write_text(text, encoding="utf-8")

    def known(self, digest: str) -> bool:
        return digest in self.data["documents"]

    def record_document(self, digest: str, record: dict[str, Any]) -> None:
        record["recorded_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
        self.data["documents"][digest] = record
        sender = record.get("card", {}).get("sender")
        if sender and record.get("status") == "verified":
            key = sender_key(sender)
            entry = self.data["senders"].setdefault(key, {"count": 0, "categories": {}})
            entry["count"] += 1
            category = record["card"].get("category", "other")
            entry["categories"][category] = entry["categories"].get(category, 0) + 1
            entry["last_seen"] = record["recorded_at"]

    def sender_history(self, sender: str) -> str:
        key = sender_key(sender)
        entry = self.data["senders"].get(key)
        if entry is None and key:
            for known, value in self.data["senders"].items():
                if known and (known in key or key in known):
                    entry = value
                    break
        if not entry:
            return f"No history for '{sender}'. Treat as a first-time sender."
        usual = max(entry["categories"], key=entry["categories"].get)
        return (
            f"Seen {entry['count']} verified document(s) from this sender; "
            f"usual category: {usual}."
        )

    def set_filed(self, file_name: str, destination: str) -> None:
        for record in self.data["documents"].values():
            if record.get("file") == file_name:
                record["filed_to"] = destination

    def add_run(self, run: dict[str, Any]) -> None:
        self.data["runs"].append(run)

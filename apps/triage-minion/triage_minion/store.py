"""Tiny JSONL-backed inbox/outbox store (no database, no network)."""
from __future__ import annotations

import json
from pathlib import Path

from .policy import Ticket


class Store:
    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.inbox = self.root / "inbox.jsonl"
        self.outbox = self.root / "outbox.jsonl"
        self.drafts = self.root / "drafts.jsonl"
        self.journal = self.root / "journal.jsonl"

    
    def load_tickets(self) -> list[Ticket]:
        if not self.inbox.exists():
            return []
        out = []
        for line in self.inbox.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if not line:
                continue
            raw = json.loads(line)
            out.append(Ticket(**raw))
        return out

    def get_ticket(self, ticket_id: str) -> Ticket | None:
        return next((t for t in self.load_tickets() if t.id == ticket_id), None)

    def _append(self, path: Path, payload: dict) -> None:
        with path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(payload, ensure_ascii=False) + "\n")

    def save_draft(self, ticket_id: str, text: str) -> str:
        self._append(self.drafts, {"ticket_id": ticket_id, "text": text})
        return str(self.drafts)

    def queue_reply(self, ticket_id: str, text: str, approved_by: str) -> str:
        self._append(self.outbox, {"ticket_id": ticket_id, "text": text, "approved_by": approved_by})
        return str(self.outbox)

    def log(self, event: dict) -> None:
        self._append(self.journal, event)

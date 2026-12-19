"""Durable local memory used for duplicate detection.

The project memory is intentionally inspectable: a JSON document containing
one record for every finalized issue.  It can also be exported through
OpenMinion's public ``MemoryBundle`` type so the state remains portable.
"""

from __future__ import annotations

import hashlib
import json
import re
from datetime import datetime, timezone
from pathlib import Path

from pydantic import BaseModel, Field

from .models import Category, DuplicateCandidate, IssueRecord, Severity, TriageDecision

_STOPWORDS = {
    "a",
    "an",
    "and",
    "after",
    "before",
    "for",
    "from",
    "in",
    "into",
    "is",
    "it",
    "of",
    "on",
    "or",
    "the",
    "to",
    "when",
    "with",
}
_TOKEN_RE = re.compile(r"[a-z0-9]+")


def normalize_text(*parts: str) -> str:
    return " ".join(" ".join(parts).lower().split())


def content_tokens(*parts: str) -> set[str]:
    return {
        token
        for token in _TOKEN_RE.findall(normalize_text(*parts))
        if len(token) > 1 and token not in _STOPWORDS
    }


def fingerprint(*parts: str) -> str:
    return hashlib.sha256(normalize_text(*parts).encode("utf-8")).hexdigest()


class MemoryItem(BaseModel):
    issue_id: str
    title: str
    body: str
    content_fingerprint: str
    tokens: list[str] = Field(default_factory=list)
    category: Category
    severity: Severity
    finalized_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class TriageMemory:
    """JSON-backed memory of finalized triage decisions."""

    def __init__(self, path: Path, *, similarity_threshold: float = 0.58) -> None:
        self.path = path
        self.similarity_threshold = similarity_threshold
        self.items: list[MemoryItem] = []
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            self.items = []
            return
        payload = json.loads(self.path.read_text(encoding="utf-8"))
        self.items = [MemoryItem.model_validate(item) for item in payload]

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        payload = [item.model_dump(mode="json") for item in self.items]
        self.path.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2) + "\n",
            encoding="utf-8",
        )

    def contains(self, issue_id: str) -> bool:
        return any(item.issue_id == issue_id for item in self.items)

    def find_candidates(
        self,
        issue: IssueRecord,
        *,
        extra_items: list[MemoryItem] | None = None,
        limit: int = 3,
    ) -> list[DuplicateCandidate]:
        """Return likely duplicates from finalized memory and this run."""

        issue_fingerprint = fingerprint(issue.title, issue.body)
        issue_tokens = content_tokens(issue.title, issue.body)
        candidates: list[DuplicateCandidate] = []

        for item in [*self.items, *(extra_items or [])]:
            if item.issue_id == issue.issue_id:
                continue
            if item.content_fingerprint == issue_fingerprint:
                candidates.append(
                    DuplicateCandidate(
                        issue_id=item.issue_id,
                        title=item.title,
                        similarity=1.0,
                        reason="exact normalized content fingerprint",
                    )
                )
                continue

            known_tokens = set(item.tokens)
            union = issue_tokens | known_tokens
            similarity = (
                len(issue_tokens & known_tokens) / len(union) if union else 0.0
            )
            if similarity >= self.similarity_threshold:
                candidates.append(
                    DuplicateCandidate(
                        issue_id=item.issue_id,
                        title=item.title,
                        similarity=round(similarity, 4),
                        reason="token Jaccard similarity above threshold",
                    )
                )

        candidates.sort(key=lambda candidate: candidate.similarity, reverse=True)
        # Keep at most one candidate per prior issue.
        unique: list[DuplicateCandidate] = []
        seen: set[str] = set()
        for candidate in candidates:
            if candidate.issue_id not in seen:
                unique.append(candidate)
                seen.add(candidate.issue_id)
            if len(unique) >= limit:
                break
        return unique

    def remember(self, issue: IssueRecord, decision: TriageDecision) -> MemoryItem:
        item = MemoryItem(
            issue_id=issue.issue_id,
            title=issue.title,
            body=issue.body,
            content_fingerprint=fingerprint(issue.title, issue.body),
            tokens=sorted(content_tokens(issue.title, issue.body)),
            category=decision.category,
            severity=decision.severity,
        )
        self.items = [
            existing for existing in self.items if existing.issue_id != issue.issue_id
        ]
        self.items.append(item)
        self.save()
        return item

    def as_memory_item(
        self, issue: IssueRecord, decision: TriageDecision
    ) -> MemoryItem:
        """Build a non-persisted item for duplicate checks within one run."""

        return MemoryItem(
            issue_id=issue.issue_id,
            title=issue.title,
            body=issue.body,
            content_fingerprint=fingerprint(issue.title, issue.body),
            tokens=sorted(content_tokens(issue.title, issue.body)),
            category=decision.category,
            severity=decision.severity,
        )

    def export_bundle(self, path: Path) -> Path:
        """Export memory via OpenMinion's public MemoryBundle JSON shape."""

        from openminion import MemoryBundle

        bundle = MemoryBundle(
            items=[item.model_dump(mode="json") for item in self.items],
            metadata={
                "project": "TriageMinion",
                "purpose": "finalized issue-triage memory",
                "item_count": len(self.items),
            },
        )
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(bundle.to_json() + "\n", encoding="utf-8")
        return path

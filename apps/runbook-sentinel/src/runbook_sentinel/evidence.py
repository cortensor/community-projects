"""Application-owned SQLite audit store and immutable tool evidence ledger."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class EvidenceEntry:
    """Immutable record of one deterministic read-only tool observation."""

    evidence_id: str
    tool_name: str
    arguments: dict[str, Any]
    payload: dict[str, Any]
    digest: str
    recorded_at: str


class EvidenceLedger:
    """In-run append-only ledger of tool observations used for grounding and fallback."""

    def __init__(self) -> None:
        self._entries: list[EvidenceEntry] = []

    def record(
        self,
        *,
        tool_name: str,
        arguments: dict[str, Any],
        payload: dict[str, Any],
    ) -> EvidenceEntry:
        serialized = json.dumps(payload, sort_keys=True, default=str)
        digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:16]
        for existing in self._entries:
            if existing.tool_name == tool_name and existing.digest == digest:
                return existing
        entry = EvidenceEntry(
            evidence_id=f"ev-{len(self._entries) + 1}-{digest[:8]}",
            tool_name=tool_name,
            arguments=dict(arguments),
            payload=dict(payload),
            digest=digest,
            recorded_at=datetime.now(timezone.utc).isoformat(),
        )
        self._entries.append(entry)
        return entry

    @property
    def entries(self) -> list[EvidenceEntry]:
        return list(self._entries)

    def by_tool(self, tool_name: str) -> list[EvidenceEntry]:
        return [item for item in self._entries if item.tool_name == tool_name]

    def summary_payload(self) -> dict[str, Any]:
        return {
            "count": len(self._entries),
            "entries": [
                {
                    "evidence_id": item.evidence_id,
                    "tool_name": item.tool_name,
                    "digest": item.digest,
                    "payload": item.payload,
                }
                for item in self._entries
            ],
        }


@dataclass(frozen=True)
class RequestRecord:
    """Application-owned request lifecycle row linked to OpenMinion runtime IDs."""

    request_id: str
    repo_path: str
    session_id: str
    status: str
    run_id: str = ""
    result_id: str = ""
    verdict: str = ""
    report_path: str = ""
    evidence_digest: str = ""
    created_at: str = field(
        default_factory=lambda: datetime.now(timezone.utc).isoformat()
    )


class AuditStore:
    """SQLite store linking application request IDs to OpenMinion session/run IDs."""

    def __init__(self, db_path: str | Path) -> None:
        self.path = Path(db_path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS triage_requests (
                    request_id TEXT PRIMARY KEY,
                    repo_path TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    status TEXT NOT NULL,
                    run_id TEXT NOT NULL DEFAULT '',
                    result_id TEXT NOT NULL DEFAULT '',
                    verdict TEXT NOT NULL DEFAULT '',
                    report_path TEXT NOT NULL DEFAULT '',
                    evidence_digest TEXT NOT NULL DEFAULT '',
                    created_at TEXT NOT NULL
                )
                """
            )

    def create_or_get(
        self,
        *,
        request_id: str,
        repo_path: str,
        session_id: str,
    ) -> RequestRecord:
        normalized_id = request_id.strip()
        if not normalized_id:
            raise ValueError("request_id must be non-empty")
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR IGNORE INTO triage_requests (
                    request_id, repo_path, session_id, status, created_at
                ) VALUES (?, ?, ?, 'pending', ?)
                """,
                (normalized_id, repo_path, session_id, now),
            )
        record = self.get(normalized_id)
        if record is None:
            raise RuntimeError("Failed to create triage request record")
        if record.repo_path != repo_path:
            raise ValueError(
                f"request_id {normalized_id!r} already belongs to repo {record.repo_path!r}"
            )
        return record

    def get(self, request_id: str) -> RequestRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                """
                SELECT request_id, repo_path, session_id, status, run_id,
                       result_id, verdict, report_path, evidence_digest, created_at
                FROM triage_requests WHERE request_id = ?
                """,
                (request_id.strip(),),
            ).fetchone()
        return RequestRecord(*row) if row is not None else None

    def complete(
        self,
        request_id: str,
        *,
        run_id: str,
        result_id: str,
        verdict: str,
        report_path: str,
        evidence_digest: str,
    ) -> RequestRecord:
        with self._connect() as conn:
            updated = conn.execute(
                """
                UPDATE triage_requests
                SET status = 'completed',
                    run_id = ?,
                    result_id = ?,
                    verdict = ?,
                    report_path = ?,
                    evidence_digest = ?
                WHERE request_id = ? AND status = 'pending'
                """,
                (run_id, result_id, verdict, report_path, evidence_digest, request_id),
            ).rowcount
        if updated != 1:
            raise ValueError(f"request {request_id!r} is not pending")
        record = self.get(request_id)
        if record is None:
            raise RuntimeError(f"completed request {request_id!r} missing")
        return record

    def fail(self, request_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE triage_requests
                SET status = 'failed'
                WHERE request_id = ? AND status = 'pending'
                """,
                (request_id,),
            )

    def _connect(self) -> sqlite3.Connection:
        return sqlite3.connect(self.path)

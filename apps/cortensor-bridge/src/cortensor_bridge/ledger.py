"""Application-owned SQLite ledger linked to OpenMinion runtime IDs."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any


class CutoverLedger:
    """Persists application request records beside OpenMinion session/trace/result IDs."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(str(self.db_path))
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS cutover_requests (
                    request_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    trace_id TEXT NOT NULL,
                    result_id TEXT NOT NULL,
                    idempotency_key TEXT,
                    status TEXT NOT NULL,
                    approval_decision TEXT,
                    chunk_count INTEGER NOT NULL,
                    created_at TEXT NOT NULL,
                    metadata_json TEXT NOT NULL
                )
                """
            )
            conn.commit()

    def record_turn(
        self,
        *,
        request_id: str,
        session_id: str,
        trace_id: str,
        result_id: str,
        idempotency_key: str | None,
        status: str,
        approval_decision: str | None,
        chunk_count: int,
        metadata: dict[str, Any] | None = None,
    ) -> None:
        created_at = datetime.now(UTC).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO cutover_requests (
                    request_id, session_id, trace_id, result_id, idempotency_key,
                    status, approval_decision, chunk_count, created_at, metadata_json
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    request_id,
                    session_id,
                    trace_id,
                    result_id,
                    idempotency_key,
                    status,
                    approval_decision,
                    chunk_count,
                    created_at,
                    json.dumps(metadata or {}, sort_keys=True),
                ),
            )
            conn.commit()

    def list_requests(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM cutover_requests ORDER BY created_at ASC"
            ).fetchall()
        return [dict(row) for row in rows]

"""Application-owned SQLite ledger linking request IDs to OpenMinion runtime IDs."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class LedgerRecord:
    request_id: str
    target: str
    verdict: str
    score: int
    summary: str
    blockers: list[str]
    openminion_session_id: str | None
    openminion_trace_id: str | None
    openminion_run_id: str | None
    created_at: str


class QALedger:
    def __init__(self, db_path: str | Path = ".minion_qa_state/ledger.db") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS qa_runs (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    request_id TEXT UNIQUE NOT NULL,
                    target TEXT NOT NULL,
                    verdict TEXT NOT NULL,
                    score INTEGER NOT NULL,
                    summary TEXT NOT NULL,
                    blockers_json TEXT NOT NULL,
                    report_json TEXT NOT NULL,
                    openminion_session_id TEXT,
                    openminion_trace_id TEXT,
                    openminion_run_id TEXT,
                    created_at TEXT NOT NULL
                )
                """
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_qa_runs_target ON qa_runs(target, id DESC)"
            )

    def record_run(
        self,
        *,
        request_id: str,
        target: str,
        verdict: str,
        score: int,
        summary: str,
        blockers: list[str],
        report_payload: dict[str, Any],
        openminion_session_id: str | None = None,
        openminion_trace_id: str | None = None,
        openminion_run_id: str | None = None,
    ) -> LedgerRecord:
        now = datetime.now(timezone.utc).isoformat()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO qa_runs (
                    request_id, target, verdict, score, summary,
                    blockers_json, report_json,
                    openminion_session_id, openminion_trace_id, openminion_run_id, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    request_id,
                    target,
                    verdict,
                    int(score),
                    summary,
                    json.dumps(blockers),
                    json.dumps(report_payload),
                    openminion_session_id,
                    openminion_trace_id,
                    openminion_run_id,
                    now,
                ),
            )
        return LedgerRecord(
            request_id=request_id,
            target=target,
            verdict=verdict,
            score=int(score),
            summary=summary,
            blockers=list(blockers),
            openminion_session_id=openminion_session_id,
            openminion_trace_id=openminion_trace_id,
            openminion_run_id=openminion_run_id,
            created_at=now,
        )

    def get_latest_for_target(self, target: str) -> LedgerRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM qa_runs WHERE target = ? ORDER BY id DESC LIMIT 1",
                (target,),
            ).fetchone()
        if row is None:
            return None
        return self._row_to_record(row)

    def list_recent(self, target: str | None = None, limit: int = 10) -> list[LedgerRecord]:
        with self._connect() as conn:
            if target:
                rows = conn.execute(
                    "SELECT * FROM qa_runs WHERE target = ? ORDER BY id DESC LIMIT ?",
                    (target, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM qa_runs ORDER BY id DESC LIMIT ?",
                    (limit,),
                ).fetchall()
        return [self._row_to_record(r) for r in rows]

    @staticmethod
    def _row_to_record(row: sqlite3.Row) -> LedgerRecord:
        return LedgerRecord(
            request_id=str(row["request_id"]),
            target=str(row["target"]),
            verdict=str(row["verdict"]),
            score=int(row["score"]),
            summary=str(row["summary"]),
            blockers=json.loads(row["blockers_json"]),
            openminion_session_id=row["openminion_session_id"],
            openminion_trace_id=row["openminion_trace_id"],
            openminion_run_id=row["openminion_run_id"],
            created_at=str(row["created_at"]),
        )

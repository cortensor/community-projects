"""Thread-safe SQLite (WAL) persistence for Minion X-Ray trace data."""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from minion_xray.models import (
    DiagnosisReport,
    HealthFinding,
    LLMCallRecord,
    TraceRunDetail,
    TraceRunSummary,
)

RunSource = Literal["live", "demo"]
RunStatus = Literal["active", "completed", "failed"]
DiagnosisStatus = Literal["none", "running", "completed", "failed"]

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY, session_id TEXT NOT NULL, title TEXT NOT NULL,
    source TEXT NOT NULL CHECK (source IN ('live', 'demo')),
    started_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'active',
    call_count INTEGER NOT NULL DEFAULT 0, input_tokens INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0, cached_input_tokens INTEGER NOT NULL DEFAULT 0,
    cache_hit_ratio REAL NOT NULL DEFAULT 0.0,
    total_estimated_cost_usd REAL NOT NULL DEFAULT 0.0,
    finding_count INTEGER NOT NULL DEFAULT 0, health_score INTEGER,
    diagnosis_status TEXT NOT NULL DEFAULT 'none'
);
CREATE TABLE IF NOT EXISTS llm_calls (
    call_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    call_index INTEGER NOT NULL, ts TEXT NOT NULL,
    record_json TEXT NOT NULL, raw_request_json TEXT,
    UNIQUE (run_id, call_index)
);
CREATE INDEX IF NOT EXISTS idx_llm_calls_run_index ON llm_calls(run_id, call_index);
CREATE TABLE IF NOT EXISTS findings (
    finding_id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(run_id) ON DELETE CASCADE,
    ordinal INTEGER NOT NULL, payload_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_findings_run_ordinal ON findings(run_id, ordinal);
CREATE TABLE IF NOT EXISTS diagnoses (
    run_id TEXT PRIMARY KEY REFERENCES runs(run_id) ON DELETE CASCADE,
    report_json TEXT NOT NULL, saved_at TEXT NOT NULL
);
"""

_RUN_COLUMNS = (
    "run_id, session_id, title, source, started_at, updated_at, status, call_count, "
    "input_tokens, output_tokens, cached_input_tokens, cache_hit_ratio, "
    "total_estimated_cost_usd, finding_count, health_score, diagnosis_status"
)


def _utc_now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="microseconds").replace("+00:00", "Z")


class TraceStore:
    """SQLite repository for runs, calls, findings and diagnoses."""

    def __init__(self, db_path: str | Path) -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._closed = False
        self._conn = sqlite3.connect(
            str(self.db_path), check_same_thread=False, isolation_level=None
        )
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._conn.execute("PRAGMA foreign_keys=ON")
        self._conn.execute("PRAGMA synchronous=NORMAL")
        self._conn.executescript(_SCHEMA)

    def __enter__(self) -> TraceStore:
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the underlying SQLite connection (idempotent)."""

        with self._lock:
            if not self._closed:
                self._conn.close()
                self._closed = True

    def _ensure_open(self) -> None:
        if self._closed:
            raise RuntimeError("TraceStore is closed")

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        self._ensure_open()
        self._conn.execute("BEGIN IMMEDIATE")
        try:
            yield self._conn
        except BaseException:
            self._conn.execute("ROLLBACK")
            raise
        else:
            self._conn.execute("COMMIT")

    @staticmethod
    def _row_to_summary(row: sqlite3.Row) -> TraceRunSummary:
        return TraceRunSummary.model_validate(dict(row))

    @staticmethod
    def _run_exists_on(conn: sqlite3.Connection, run_id: str) -> bool:
        return conn.execute("SELECT 1 FROM runs WHERE run_id = ?", (run_id,)).fetchone() is not None

    def create_run(
        self,
        title: str = "New Session",
        *,
        run_id: str | None = None,
        session_id: str | None = None,
        source: RunSource = "live",
    ) -> TraceRunSummary:
        rid = run_id or f"run_{uuid.uuid4().hex[:12]}"
        sid = session_id or f"sess_{uuid.uuid4().hex[:12]}"
        now = _utc_now_iso()
        with self._lock, self._transaction() as conn:
            conn.execute(
                "INSERT INTO runs (run_id, session_id, title, source, started_at, updated_at) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                (rid, sid, title, source, now, now),
            )
            row = conn.execute(
                f"SELECT {_RUN_COLUMNS} FROM runs WHERE run_id = ?", (rid,)
            ).fetchone()
        assert row is not None
        return self._row_to_summary(row)

    def run_exists(self, run_id: str) -> bool:
        with self._lock:
            self._ensure_open()
            return self._run_exists_on(self._conn, run_id)

    def list_runs(self) -> list[TraceRunSummary]:
        with self._lock:
            self._ensure_open()
            rows = self._conn.execute(
                f"SELECT {_RUN_COLUMNS} FROM runs ORDER BY updated_at DESC, rowid DESC"
            ).fetchall()
        return [self._row_to_summary(row) for row in rows]

    def _select_calls(self, run_id: str) -> list[LLMCallRecord]:
        rows = self._conn.execute(
            "SELECT record_json FROM llm_calls WHERE run_id = ? ORDER BY call_index ASC",
            (run_id,),
        ).fetchall()
        return [LLMCallRecord.model_validate_json(row["record_json"]) for row in rows]

    def _select_findings(self, run_id: str) -> list[HealthFinding]:
        rows = self._conn.execute(
            "SELECT payload_json FROM findings WHERE run_id = ? ORDER BY ordinal ASC",
            (run_id,),
        ).fetchall()
        return [HealthFinding.model_validate_json(row["payload_json"]) for row in rows]

    def get_run_detail(self, run_id: str) -> TraceRunDetail | None:
        with self._lock:
            self._ensure_open()
            row = self._conn.execute(
                f"SELECT {_RUN_COLUMNS} FROM runs WHERE run_id = ?", (run_id,)
            ).fetchone()
            if row is None:
                return None
            summary = self._row_to_summary(row)
            calls = self._select_calls(run_id)
            findings = self._select_findings(run_id)
            diag_row = self._conn.execute(
                "SELECT report_json FROM diagnoses WHERE run_id = ?", (run_id,)
            ).fetchone()
        diagnosis = (
            DiagnosisReport.model_validate_json(diag_row["report_json"]) if diag_row else None
        )
        return TraceRunDetail(
            **summary.model_dump(), calls=calls, findings=findings, latest_diagnosis=diagnosis
        )

    def delete_run(self, run_id: str) -> bool:
        with self._lock, self._transaction() as conn:
            cursor = conn.execute("DELETE FROM runs WHERE run_id = ?", (run_id,))
            return cursor.rowcount > 0

    def get_next_call_index(self, run_id: str) -> int:
        with self._lock:
            self._ensure_open()
            row = self._conn.execute(
                "SELECT COALESCE(MAX(call_index), 0) + 1 AS next_index FROM llm_calls "
                "WHERE run_id = ?",
                (run_id,),
            ).fetchone()
        return int(row["next_index"])

    def _refresh_run_aggregates(self, conn: sqlite3.Connection, run_id: str) -> None:
        rows = conn.execute(
            "SELECT record_json FROM llm_calls WHERE run_id = ?", (run_id,)
        ).fetchall()
        calls = [LLMCallRecord.model_validate_json(row["record_json"]) for row in rows]
        input_tokens = sum(call.input_tokens for call in calls)
        cached = sum(call.cached_input_tokens for call in calls)
        ratio = min(1.0, max(0.0, cached / input_tokens)) if input_tokens > 0 else 0.0
        conn.execute(
            "UPDATE runs SET call_count = ?, input_tokens = ?, output_tokens = ?, "
            "cached_input_tokens = ?, cache_hit_ratio = ?, total_estimated_cost_usd = ?, "
            "updated_at = ? WHERE run_id = ?",
            (
                len(calls),
                input_tokens,
                sum(call.output_tokens for call in calls),
                cached,
                round(ratio, 6),
                round(sum(call.estimated_cost_usd for call in calls), 6),
                _utc_now_iso(),
                run_id,
            ),
        )

    def insert_call(
        self, record: LLMCallRecord, raw_request_json: str | None = None
    ) -> LLMCallRecord:
        with self._lock, self._transaction() as conn:
            if not self._run_exists_on(conn, record.run_id):
                raise KeyError(f"Unknown run_id: {record.run_id}")
            conn.execute(
                "INSERT INTO llm_calls (call_id, run_id, call_index, ts, record_json, "
                "raw_request_json) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    record.call_id,
                    record.run_id,
                    record.call_index,
                    record.ts,
                    record.model_dump_json(),
                    raw_request_json,
                ),
            )
            self._refresh_run_aggregates(conn, record.run_id)
        return record

    def get_calls_for_run(self, run_id: str) -> list[LLMCallRecord]:
        with self._lock:
            self._ensure_open()
            return self._select_calls(run_id)

    def get_last_call_raw(self, run_id: str) -> tuple[LLMCallRecord, dict[str, Any] | None] | None:
        with self._lock:
            self._ensure_open()
            row = self._conn.execute(
                "SELECT record_json, raw_request_json FROM llm_calls "
                "WHERE run_id = ? ORDER BY call_index DESC LIMIT 1",
                (run_id,),
            ).fetchone()
        if row is None:
            return None
        record = LLMCallRecord.model_validate_json(row["record_json"])
        raw_text = row["raw_request_json"]
        if raw_text is None or not raw_text.strip():
            return record, None
        parsed = json.loads(raw_text)
        if not isinstance(parsed, dict):
            raise ValueError("Stored raw_request_json must decode to a JSON object")
        return record, parsed

    def replace_findings(self, run_id: str, findings: list[HealthFinding]) -> list[HealthFinding]:
        with self._lock, self._transaction() as conn:
            if not self._run_exists_on(conn, run_id):
                raise KeyError(f"Unknown run_id: {run_id}")
            conn.execute("DELETE FROM findings WHERE run_id = ?", (run_id,))
            conn.executemany(
                "INSERT INTO findings (finding_id, run_id, ordinal, payload_json) "
                "VALUES (?, ?, ?, ?)",
                [
                    (item.finding_id, run_id, index, item.model_dump_json())
                    for index, item in enumerate(findings)
                ],
            )
            conn.execute(
                "UPDATE runs SET finding_count = ?, updated_at = ? WHERE run_id = ?",
                (len(findings), _utc_now_iso(), run_id),
            )
        return list(findings)

    def save_diagnosis(self, report: DiagnosisReport) -> DiagnosisReport:
        with self._lock, self._transaction() as conn:
            if not self._run_exists_on(conn, report.run_id):
                raise KeyError(f"Unknown run_id: {report.run_id}")
            now = _utc_now_iso()
            conn.execute(
                "INSERT INTO diagnoses (run_id, report_json, saved_at) VALUES (?, ?, ?) "
                "ON CONFLICT(run_id) DO UPDATE SET report_json = excluded.report_json, "
                "saved_at = excluded.saved_at",
                (report.run_id, report.model_dump_json(), now),
            )
            conn.execute(
                "UPDATE runs SET health_score = ?, diagnosis_status = 'completed', "
                "updated_at = ? WHERE run_id = ?",
                (report.health_score, now, report.run_id),
            )
        return report

    def _update_run_field(self, run_id: str, column: str, value: str) -> None:
        with self._lock, self._transaction() as conn:
            cursor = conn.execute(
                f"UPDATE runs SET {column} = ?, updated_at = ? WHERE run_id = ?",
                (value, _utc_now_iso(), run_id),
            )
            if cursor.rowcount == 0:
                raise KeyError(f"Unknown run_id: {run_id}")

    def set_diagnosis_status(self, run_id: str, status: DiagnosisStatus) -> None:
        self._update_run_field(run_id, "diagnosis_status", status)

    def update_run_status(self, run_id: str, status: RunStatus) -> None:
        self._update_run_field(run_id, "status", status)

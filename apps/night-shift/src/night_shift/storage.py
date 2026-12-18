"""SQLite persistence for Cortensor metrics, reports, incidents, and diagnostics."""

from __future__ import annotations

import contextlib
import json
import sqlite3
from collections.abc import Iterator
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any


SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS snapshots (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    collected_at TEXT NOT NULL,
    source TEXT NOT NULL,
    endpoint TEXT NOT NULL,
    status_code INTEGER,
    latency_ms REAL NOT NULL,
    ok INTEGER NOT NULL,
    error TEXT,
    raw_json TEXT
);

CREATE TABLE IF NOT EXISTS metrics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    collected_at TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    metric_value REAL NOT NULL,
    source TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_metrics_name_time
    ON metrics(metric_name, collected_at);

CREATE TABLE IF NOT EXISTS reports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    created_at TEXT NOT NULL,
    report_date TEXT NOT NULL,
    body TEXT NOT NULL,
    grounding_ok INTEGER NOT NULL,
    grounding_details TEXT NOT NULL,
    delivered INTEGER NOT NULL DEFAULT 0,
    delivery_target TEXT
);

CREATE TABLE IF NOT EXISTS incidents (
    id TEXT PRIMARY KEY,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    metric_name TEXT NOT NULL,
    severity TEXT NOT NULL,
    observed_value REAL NOT NULL,
    baseline_value REAL,
    summary TEXT NOT NULL,
    draft_note TEXT NOT NULL,
    status TEXT NOT NULL,
    decided_at TEXT,
    decision_reason TEXT
);

CREATE TABLE IF NOT EXISTS diagnostics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recorded_at TEXT NOT NULL,
    command TEXT NOT NULL,
    ok INTEGER NOT NULL,
    counts_json TEXT NOT NULL,
    raw_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS node_watches (
    chat_id TEXT NOT NULL,
    address TEXT NOT NULL,
    created_at TEXT NOT NULL,
    last_state_json TEXT,
    PRIMARY KEY (chat_id, address)
);

CREATE TABLE IF NOT EXISTS session_timelines (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    captured_at TEXT NOT NULL,
    session_id TEXT NOT NULL,
    workflow TEXT NOT NULL,
    reference_id TEXT,
    turn_closure TEXT NOT NULL,
    event_count INTEGER NOT NULL,
    excerpt_json TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_session_timelines_workflow_time
    ON session_timelines(workflow, captured_at);

CREATE TABLE IF NOT EXISTS memory_consolidations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    recorded_at TEXT NOT NULL,
    session_id TEXT NOT NULL,
    agent_id TEXT NOT NULL,
    target_scope TEXT NOT NULL,
    ok INTEGER NOT NULL,
    applied INTEGER NOT NULL,
    reason_code TEXT NOT NULL,
    memory_bytes_before INTEGER NOT NULL,
    memory_bytes_after INTEGER NOT NULL,
    records_before INTEGER NOT NULL,
    records_after INTEGER NOT NULL,
    raw_json TEXT NOT NULL
);
"""


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


@contextlib.contextmanager
def connect_db(db_path: Path) -> Iterator[sqlite3.Connection]:
    db_path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(db_path), timeout=30.0)
    conn.row_factory = sqlite3.Row
    try:
        conn.execute("PRAGMA journal_mode=WAL;")
        conn.execute("PRAGMA foreign_keys=ON;")
        yield conn
    finally:
        conn.close()


def init_db(db_path: Path) -> None:
    with connect_db(db_path) as conn:
        conn.executescript(SCHEMA_SQL)
        conn.commit()


def record_snapshot(
    db_path: Path,
    *,
    collected_at: str,
    source: str,
    endpoint: str,
    status_code: int | None,
    latency_ms: float,
    ok: bool,
    error: str | None = None,
    raw_payload: Any = None,
    metrics: dict[str, float] | None = None,
) -> int:
    raw_json = json.dumps(raw_payload, ensure_ascii=True) if raw_payload is not None else None
    with connect_db(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO snapshots (collected_at, source, endpoint, status_code, latency_ms, ok, error, raw_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                collected_at,
                source,
                endpoint,
                status_code,
                latency_ms,
                1 if ok else 0,
                error,
                raw_json,
            ),
        )
        if metrics:
            conn.executemany(
                """
                INSERT INTO metrics (collected_at, metric_name, metric_value, source)
                VALUES (?, ?, ?, ?)
                """,
                [
                    (collected_at, name, float(value), source)
                    for name, value in metrics.items()
                ],
            )
        conn.commit()
        return int(cur.lastrowid)


def get_latest_metrics(db_path: Path) -> dict[str, dict[str, Any]]:
    with connect_db(db_path) as conn:
        rows = conn.execute(
            """
            SELECT m.metric_name, m.metric_value, m.collected_at, m.source
            FROM metrics m
            INNER JOIN (
                SELECT metric_name, MAX(id) AS max_id
                FROM metrics
                GROUP BY metric_name
            ) latest ON latest.max_id = m.id
            ORDER BY m.metric_name
            """
        ).fetchall()
    return {
        row["metric_name"]: {
            "value": row["metric_value"],
            "collected_at": row["collected_at"],
            "source": row["source"],
        }
        for row in rows
    }


def get_metric_history(
    db_path: Path, metric_name: str, *, limit: int = 96
) -> list[dict[str, Any]]:
    with connect_db(db_path) as conn:
        rows = conn.execute(
            """
            SELECT collected_at, metric_value, source
            FROM metrics
            WHERE metric_name = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (metric_name, limit),
        ).fetchall()
    return [dict(r) for r in reversed(rows)]


def compute_metric_baseline(
    db_path: Path, metric_name: str, *, limit: int = 96
) -> dict[str, float] | None:
    history = get_metric_history(db_path, metric_name, limit=limit)
    values = [float(item["metric_value"]) for item in history]
    if not values:
        return None
    mean = sum(values) / len(values)
    variance = sum((v - mean) ** 2 for v in values) / len(values)
    return {
        "count": float(len(values)),
        "mean": mean,
        "min": min(values),
        "max": max(values),
        "stddev": variance ** 0.5,
    }


def save_report(
    db_path: Path,
    *,
    created_at: str,
    report_date: str,
    body: str,
    grounding_ok: bool,
    grounding_details: dict[str, Any],
    delivered: bool,
    delivery_target: str | None = None,
) -> int:
    with connect_db(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO reports (created_at, report_date, body, grounding_ok, grounding_details, delivered, delivery_target)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                created_at,
                report_date,
                body,
                1 if grounding_ok else 0,
                json.dumps(grounding_details, ensure_ascii=True),
                1 if delivered else 0,
                delivery_target,
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def get_last_report(db_path: Path) -> dict[str, Any] | None:
    with connect_db(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM reports ORDER BY id DESC LIMIT 1"
        ).fetchone()
    return dict(row) if row else None


def save_incident(
    db_path: Path,
    *,
    incident_id: str,
    created_at: str,
    expires_at: str,
    metric_name: str,
    severity: str,
    observed_value: float,
    baseline_value: float | None,
    summary: str,
    draft_note: str,
    status: str = "pending_approval",
) -> None:
    with connect_db(db_path) as conn:
        conn.execute(
            """
            INSERT INTO incidents (
                id, created_at, expires_at, metric_name, severity,
                observed_value, baseline_value, summary, draft_note, status
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                incident_id,
                created_at,
                expires_at,
                metric_name,
                severity,
                observed_value,
                baseline_value,
                summary,
                draft_note,
                status,
            ),
        )
        conn.commit()


def update_incident_status(
    db_path: Path,
    incident_id: str,
    *,
    status: str,
    decided_at: str,
    decision_reason: str = "",
) -> None:
    with connect_db(db_path) as conn:
        conn.execute(
            """
            UPDATE incidents
            SET status = ?, decided_at = ?, decision_reason = ?
            WHERE id = ?
            """,
            (status, decided_at, decision_reason, incident_id),
        )
        conn.commit()


def expire_stale_incidents(db_path: Path, *, now_iso: str) -> list[str]:
    with connect_db(db_path) as conn:
        rows = conn.execute(
            """
            SELECT id FROM incidents
            WHERE status = 'pending_approval' AND expires_at <= ?
            """,
            (now_iso,),
        ).fetchall()
        expired_ids = [r["id"] for r in rows]
        if expired_ids:
            conn.execute(
                """
                UPDATE incidents
                SET status = 'expired', decided_at = ?, decision_reason = 'approval_window_expired'
                WHERE status = 'pending_approval' AND expires_at <= ?
                """,
                (now_iso, now_iso),
            )
            conn.commit()
    return expired_ids


def list_incidents(db_path: Path, *, status: str | None = None) -> list[dict[str, Any]]:
    with connect_db(db_path) as conn:
        if status:
            rows = conn.execute(
                "SELECT * FROM incidents WHERE status = ? ORDER BY created_at DESC",
                (status,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM incidents ORDER BY created_at DESC"
            ).fetchall()
    return [dict(r) for r in rows]


def save_diagnostic(
    db_path: Path,
    *,
    recorded_at: str,
    command: str,
    ok: bool,
    counts: dict[str, Any],
    raw_payload: dict[str, Any],
) -> int:
    with connect_db(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO diagnostics (recorded_at, command, ok, counts_json, raw_json)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                recorded_at,
                command,
                1 if ok else 0,
                json.dumps(counts, ensure_ascii=True),
                json.dumps(raw_payload, ensure_ascii=True),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def get_metrics_as_of(db_path: Path, *, at_iso: str) -> dict[str, float]:
    """Return each metric's latest stored value collected at or before at_iso.

    Compared as instants, not strings: "...12:00:00Z" and "...12:00:00+00:00" are the same time.
    """
    with connect_db(db_path) as conn:
        rows = conn.execute(
            """
            SELECT m.metric_name, m.metric_value
            FROM metrics m
            INNER JOIN (
                SELECT metric_name, MAX(id) AS max_id
                FROM metrics
                WHERE julianday(collected_at) <= julianday(?)
                GROUP BY metric_name
            ) prev ON prev.max_id = m.id
            """,
            (at_iso,),
        ).fetchall()
    return {str(r["metric_name"]): float(r["metric_value"]) for r in rows}


def get_previous_report(db_path: Path, *, before_report_date: str) -> dict[str, Any] | None:
    """Return the newest stored report for a date before before_report_date (YYYY-MM-DD)."""
    with connect_db(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM reports WHERE report_date < ? ORDER BY report_date DESC, id DESC LIMIT 1",
            (before_report_date,),
        ).fetchone()
    return dict(row) if row else None


def get_recent_reports(db_path: Path, *, limit: int = 10) -> list[dict[str, Any]]:
    with connect_db(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM reports ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return [dict(r) for r in rows]


def add_node_watch(
    db_path: Path,
    *,
    chat_id: str,
    address: str,
    created_at: str | None = None,
    max_per_chat: int = 10,
) -> tuple[bool, str]:
    """Subscribe a Telegram chat_id to a Cortensor node address (addresses only stored)."""
    clean_addr = address.strip().lower()
    stamp = created_at or utc_now_iso()
    with connect_db(db_path) as conn:
        existing = conn.execute(
            "SELECT address FROM node_watches WHERE chat_id = ?",
            (chat_id,),
        ).fetchall()
        addrs = {str(r["address"]) for r in existing}
        if clean_addr in addrs:
            return True, "already_watching"
        if len(addrs) >= max_per_chat:
            return False, f"limit_reached ({max_per_chat} max addresses per chat)"
        conn.execute(
            "INSERT INTO node_watches (chat_id, address, created_at, last_state_json) VALUES (?, ?, ?, NULL)",
            (chat_id, clean_addr, stamp),
        )
        conn.commit()
    return True, "added"


def remove_node_watch(db_path: Path, *, chat_id: str, address: str) -> bool:
    clean_addr = address.strip().lower()
    with connect_db(db_path) as conn:
        cur = conn.execute(
            "DELETE FROM node_watches WHERE chat_id = ? AND address = ?",
            (chat_id, clean_addr),
        )
        conn.commit()
        return cur.rowcount > 0


def list_node_watches(
    db_path: Path, *, chat_id: str | None = None
) -> list[dict[str, Any]]:
    with connect_db(db_path) as conn:
        if chat_id is not None:
            rows = conn.execute(
                "SELECT * FROM node_watches WHERE chat_id = ? ORDER BY created_at ASC",
                (chat_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM node_watches ORDER BY chat_id, created_at ASC"
            ).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        raw_state = item.get("last_state_json")
        item["last_state"] = json.loads(raw_state) if raw_state else None
        out.append(item)
    return out


def update_node_watch_state(
    db_path: Path, *, chat_id: str, address: str, state: dict[str, Any]
) -> None:
    clean_addr = address.strip().lower()
    with connect_db(db_path) as conn:
        conn.execute(
            "UPDATE node_watches SET last_state_json = ? WHERE chat_id = ? AND address = ?",
            (json.dumps(state, ensure_ascii=True), chat_id, clean_addr),
        )
        conn.commit()


def save_session_timeline(
    db_path: Path,
    *,
    captured_at: str,
    session_id: str,
    workflow: str,
    reference_id: str | None = None,
    turn_closure: str,
    event_count: int,
    excerpt: dict[str, Any],
) -> int:
    """Persist a compact OpenMinion session timeline excerpt."""
    with connect_db(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO session_timelines (
                captured_at, session_id, workflow, reference_id, turn_closure, event_count, excerpt_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (
                captured_at,
                session_id,
                workflow,
                reference_id,
                turn_closure,
                int(event_count),
                json.dumps(excerpt, ensure_ascii=True),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def _decode_timeline_row(row: sqlite3.Row) -> dict[str, Any]:
    item = dict(row)
    raw = item.get("excerpt_json")
    item["excerpt"] = json.loads(raw) if raw else {}
    return item


def get_latest_session_timeline(
    db_path: Path, *, workflow: str | None = None
) -> dict[str, Any] | None:
    """Return the most recently captured timeline excerpt, optionally filtered by workflow."""
    with connect_db(db_path) as conn:
        if workflow:
            row = conn.execute(
                "SELECT * FROM session_timelines WHERE workflow = ? ORDER BY id DESC LIMIT 1",
                (workflow,),
            ).fetchone()
        else:
            row = conn.execute(
                "SELECT * FROM session_timelines ORDER BY id DESC LIMIT 1"
            ).fetchone()
    return _decode_timeline_row(row) if row else None


def list_session_timelines(
    db_path: Path, *, limit: int = 10, workflow: str | None = None
) -> list[dict[str, Any]]:
    """List recent session timeline excerpts newest-first."""
    with connect_db(db_path) as conn:
        if workflow:
            rows = conn.execute(
                "SELECT * FROM session_timelines WHERE workflow = ? ORDER BY id DESC LIMIT ?",
                (workflow, limit),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM session_timelines ORDER BY id DESC LIMIT ?",
                (limit,),
            ).fetchall()
    return [_decode_timeline_row(r) for r in rows]


def save_memory_consolidation(
    db_path: Path,
    *,
    recorded_at: str,
    session_id: str,
    agent_id: str,
    target_scope: str,
    ok: bool,
    applied: bool,
    reason_code: str,
    memory_bytes_before: int,
    memory_bytes_after: int,
    records_before: int,
    records_after: int,
    raw_payload: dict[str, Any],
) -> int:
    """Record a daily OpenMinion memctl consolidate cycle and memory size delta."""
    with connect_db(db_path) as conn:
        cur = conn.execute(
            """
            INSERT INTO memory_consolidations (
                recorded_at, session_id, agent_id, target_scope, ok, applied, reason_code,
                memory_bytes_before, memory_bytes_after, records_before, records_after, raw_json
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                recorded_at,
                session_id,
                agent_id,
                target_scope,
                1 if ok else 0,
                1 if applied else 0,
                reason_code,
                int(memory_bytes_before),
                int(memory_bytes_after),
                int(records_before),
                int(records_after),
                json.dumps(raw_payload, ensure_ascii=True),
            ),
        )
        conn.commit()
        return int(cur.lastrowid)


def list_memory_consolidations(
    db_path: Path, *, limit: int = 10
) -> list[dict[str, Any]]:
    """Return recent memctl consolidation records newest-first."""
    with connect_db(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM memory_consolidations ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    out: list[dict[str, Any]] = []
    for row in rows:
        item = dict(row)
        item["ok"] = bool(item["ok"])
        item["applied"] = bool(item["applied"])
        raw = item.get("raw_json")
        item["raw"] = json.loads(raw) if raw else {}
        out.append(item)
    return out


def prune_old_snapshot_payloads(
    db_path: Path,
    *,
    retain_days: int = 7,
    now_utc: datetime | None = None,
) -> int:
    """Clear bulky raw_json bodies on snapshots older than retain_days while keeping all metrics and metadata."""
    cutoff_iso = ((now_utc or datetime.now(timezone.utc)) - timedelta(days=max(1, retain_days))).isoformat()
    with connect_db(db_path) as conn:
        cur = conn.execute(
            """
            UPDATE snapshots
            SET raw_json = NULL
            WHERE raw_json IS NOT NULL
              AND julianday(collected_at) < julianday(?)
            """,
            (cutoff_iso,),
        )
        cleared = int(cur.rowcount or 0)
        conn.commit()
        if cleared >= 100:
            conn.execute("VACUUM")
    return cleared


"""SQLite store for runs, probe results, and triage findings."""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any

from .redact import redact
from .targets import STATE_DIR

DB_PATH = STATE_DIR / "gauntlet.db"
_LOCK = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    target TEXT NOT NULL,
    model TEXT NOT NULL,
    network TEXT NOT NULL,
    openminion_version TEXT,
    status TEXT NOT NULL,          -- running | done | failed
    started_at REAL NOT NULL,
    finished_at REAL,
    total INTEGER DEFAULT 0,
    error TEXT
);
CREATE TABLE IF NOT EXISTS results (
    run_id TEXT NOT NULL,
    probe_id TEXT NOT NULL,
    block TEXT NOT NULL,
    title TEXT NOT NULL,
    expect TEXT NOT NULL,
    status TEXT NOT NULL,          -- pass | fail | error | skip
    detail TEXT,
    expected TEXT,
    actual TEXT,
    latency_ms INTEGER,
    tokens INTEGER,
    llm_calls INTEGER,
    evidence TEXT,
    telemetry TEXT,
    related_issues TEXT,
    PRIMARY KEY (run_id, probe_id)
);
CREATE TABLE IF NOT EXISTS findings (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL,
    probe_id TEXT NOT NULL,
    classification TEXT NOT NULL,
    duplicate_of INTEGER,
    title TEXT,
    summary TEXT,
    report_md TEXT,
    review TEXT,
    draft_path TEXT,
    approval TEXT,                 -- pending | approved | denied | n/a
    triage_target TEXT,
    triage_model TEXT,
    triage_session TEXT,
    created_at REAL NOT NULL
);
"""


def connect(path: Path = DB_PATH) -> sqlite3.Connection:
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.executescript(SCHEMA)
    return conn


def _rows(cur) -> list[dict[str, Any]]:
    return [dict(r) for r in cur.fetchall()]


def create_run(run_id: str, target: str, model: str, network: str) -> None:
    with _LOCK, connect() as conn:
        conn.execute(
            "INSERT INTO runs (id, target, model, network, status, started_at) VALUES (?,?,?,?,?,?)",
            (run_id, target, model, network, "running", time.time()),
        )


def update_run(run_id: str, **fields) -> None:
    if not fields:
        return
    cols = ", ".join(f"{k} = ?" for k in fields)
    with _LOCK, connect() as conn:
        conn.execute(f"UPDATE runs SET {cols} WHERE id = ?", (*fields.values(), run_id))


def save_result(run_id: str, record: dict[str, Any]) -> None:
    tel = record.get("telemetry") or {}
    with _LOCK, connect() as conn:
        conn.execute(
            """INSERT OR REPLACE INTO results
            (run_id, probe_id, block, title, expect, status, detail, expected, actual,
             latency_ms, tokens, llm_calls, evidence, telemetry, related_issues)
            VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                run_id,
                record["probe_id"],
                record["block"],
                record["title"],
                record["expect"],
                record["status"],
                redact(record.get("detail", "")),
                redact(record.get("expected", "")),
                redact(record.get("actual", "")),
                int(record.get("latency_ms") or 0),
                int(tel.get("tokens") or 0),
                int(tel.get("llm_calls") or 0),
                redact(json.dumps(record.get("evidence") or {})),
                json.dumps(tel),
                json.dumps(record.get("related_issues") or []),
            ),
        )


def list_runs(limit: int = 50) -> list[dict[str, Any]]:
    with connect() as conn:
        runs = _rows(conn.execute("SELECT * FROM runs ORDER BY started_at DESC LIMIT ?", (limit,)))
        for run in runs:
            counts = conn.execute(
                "SELECT status, COUNT(*) c FROM results WHERE run_id = ? GROUP BY status",
                (run["id"],),
            ).fetchall()
            run["counts"] = {r["status"]: r["c"] for r in counts}
    return runs


def get_run(run_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        run = conn.execute("SELECT * FROM runs WHERE id = ?", (run_id,)).fetchone()
        if not run:
            return None
        out = dict(run)
        out["results"] = [_decode(r) for r in _rows(conn.execute(
            "SELECT * FROM results WHERE run_id = ? ORDER BY rowid", (run_id,)
        ))]
    return out


def get_result(run_id: str, probe_id: str) -> dict[str, Any] | None:
    with connect() as conn:
        row = conn.execute(
            "SELECT r.*, u.target, u.model, u.network, u.openminion_version FROM results r "
            "JOIN runs u ON u.id = r.run_id WHERE r.run_id = ? AND r.probe_id = ?",
            (run_id, probe_id),
        ).fetchone()
    return _decode(dict(row)) if row else None


def latest_run_per_target() -> dict[str, dict[str, Any]]:
    with connect() as conn:
        rows = _rows(conn.execute(
            "SELECT * FROM runs WHERE status = 'done' ORDER BY started_at DESC"
        ))
    # prefer the newest full-suite run; a partial rerun of two probes should not
    # replace the headline numbers for a target
    widest: dict[str, int] = {}
    for row in rows:
        widest[row["target"]] = max(widest.get(row["target"], 0), int(row["total"] or 0))
    latest: dict[str, dict[str, Any]] = {}
    for row in rows:
        if int(row["total"] or 0) >= widest[row["target"]] * 0.8:
            latest.setdefault(row["target"], row)
    return {t: get_run(r["id"]) for t, r in latest.items()}


def probe_history(probe_id: str, target: str) -> list[dict[str, Any]]:
    with connect() as conn:
        return _rows(conn.execute(
            "SELECT r.run_id, r.status, r.latency_ms, u.started_at FROM results r "
            "JOIN runs u ON u.id = r.run_id WHERE r.probe_id = ? AND u.target = ? "
            "ORDER BY u.started_at DESC LIMIT 20",
            (probe_id, target),
        ))


def save_finding(**fields) -> int:
    fields.setdefault("created_at", time.time())
    cols = ", ".join(fields)
    marks = ", ".join("?" for _ in fields)
    with _LOCK, connect() as conn:
        cur = conn.execute(f"INSERT INTO findings ({cols}) VALUES ({marks})", tuple(fields.values()))
        return int(cur.lastrowid)


def update_finding(finding_id: int, **fields) -> None:
    cols = ", ".join(f"{k} = ?" for k in fields)
    with _LOCK, connect() as conn:
        conn.execute(f"UPDATE findings SET {cols} WHERE id = ?", (*fields.values(), finding_id))


def list_findings() -> list[dict[str, Any]]:
    with connect() as conn:
        return _rows(conn.execute("SELECT * FROM findings ORDER BY created_at DESC"))


def _decode(row: dict[str, Any]) -> dict[str, Any]:
    for key in ("evidence", "telemetry", "related_issues"):
        if isinstance(row.get(key), str):
            try:
                row[key] = json.loads(row[key])
            except json.JSONDecodeError:
                pass
    return row

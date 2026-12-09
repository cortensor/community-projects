"""Read-only access to the OpenMinion telemetry database."""

from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

TELEMETRY_RELPATH = Path(".openminion") / "telemetry" / "telemetry.db"

OPS = (">=", "<=", "==", "!=", ">", "<", "in", "contains", "matches")


@dataclass
class Event:
    event_type: str
    session_id: str
    timestamp: float
    data: dict[str, Any] = field(default_factory=dict)


def telemetry_db_path(home: str | Path) -> Path:
    return Path(home) / TELEMETRY_RELPATH


def query_events(
    home: str | Path,
    event_type: str,
    *,
    session_prefix: str | None = None,
    since: float | None = None,
    until: float | None = None,
) -> list[Event]:
    """Return events of one type, oldest first. A missing database gives an empty list.

    The database is opened with ``mode=ro`` so a live runtime is not disturbed.
    """
    db = telemetry_db_path(home)
    if not db.exists():
        return []
    sql = "SELECT event_type, session_id, timestamp, data FROM events WHERE event_type = ?"
    params: list[Any] = [event_type]
    if session_prefix:
        sql += " AND session_id LIKE ? ESCAPE '\\'"
        escaped = session_prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        params.append(escaped + "%")
    if since is not None:
        sql += " AND timestamp >= ?"
        params.append(since)
    if until is not None:
        sql += " AND timestamp <= ?"
        params.append(until)
    sql += " ORDER BY id"
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
    except sqlite3.Error:
        return []
    try:
        rows = conn.execute(sql, params).fetchall()
    except sqlite3.Error:
        return []
    finally:
        conn.close()
    events = []
    for etype, sid, ts, raw in rows:
        try:
            data = json.loads(raw)
        except (TypeError, ValueError):
            data = {}
        events.append(Event(etype, sid, ts, data if isinstance(data, dict) else {}))
    return events


def event_counts(home: str | Path) -> dict[str, int]:
    db = telemetry_db_path(home)
    if not db.exists():
        return {}
    try:
        conn = sqlite3.connect(f"file:{db}?mode=ro", uri=True, timeout=5)
        try:
            return dict(conn.execute("SELECT event_type, COUNT(*) FROM events GROUP BY 1"))
        finally:
            conn.close()
    except sqlite3.Error:
        return {}


def dig(data: Any, dotted: str) -> Any:
    """Look up ``a.b.c`` in nested dicts. Returns None when any hop is missing."""
    cur = data
    for part in dotted.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def compare(actual: Any, op: str, expected: Any) -> bool:
    if op not in OPS:
        raise ValueError(f"unknown operator {op!r}; use one of {', '.join(OPS)}")
    if actual is None:
        return op == "!=" and expected is not None
    try:
        if op == "==":
            return actual == expected
        if op == "!=":
            return actual != expected
        if op == "in":
            return actual in expected
        if op == "contains":
            return expected in actual
        if op == "matches":
            return re.search(str(expected), str(actual)) is not None
        if op == ">=":
            return actual >= expected
        if op == "<=":
            return actual <= expected
        if op == ">":
            return actual > expected
        if op == "<":
            return actual < expected
    except TypeError:
        return False
    return False

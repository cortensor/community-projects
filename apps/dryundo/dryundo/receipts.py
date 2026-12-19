"""App-owned SQLite ledger. OpenMinion session ids are stored beside receipts.

Agent memory is not the record of what was approved.
"""

from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class Ledger:
    def __init__(self, path: Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        return conn

    def _init(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS projects (
                    project_id TEXT PRIMARY KEY,
                    demo_token TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    db_path TEXT NOT NULL,
                    rules_json TEXT NOT NULL,
                    file_sha256 TEXT NOT NULL,
                    logical_sha256 TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS migrations (
                    migration_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    fixture_id TEXT,
                    up_sql TEXT NOT NULL,
                    down_sql TEXT NOT NULL,
                    report_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS approvals (
                    approval_id TEXT PRIMARY KEY,
                    project_id TEXT NOT NULL,
                    migration_id TEXT NOT NULL,
                    tool_name TEXT NOT NULL,
                    status TEXT NOT NULL,
                    decision TEXT,
                    result_json TEXT,
                    created_at TEXT NOT NULL,
                    decided_at TEXT
                );
                CREATE TABLE IF NOT EXISTS receipts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id TEXT NOT NULL,
                    migration_id TEXT NOT NULL,
                    decision TEXT NOT NULL,
                    mode TEXT NOT NULL,
                    session_id TEXT NOT NULL,
                    run_id TEXT NOT NULL,
                    thread_id TEXT NOT NULL,
                    approval_id TEXT NOT NULL,
                    provider TEXT NOT NULL,
                    model TEXT,
                    file_sha256_before TEXT NOT NULL,
                    file_sha256_after TEXT NOT NULL,
                    logical_sha256_before TEXT NOT NULL,
                    logical_sha256_after TEXT NOT NULL,
                    file_unchanged INTEGER NOT NULL,
                    openminion_ids INTEGER NOT NULL,
                    note TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS traces (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    project_id TEXT NOT NULL,
                    migration_id TEXT,
                    kind TEXT NOT NULL,
                    payload_json TEXT NOT NULL,
                    created_at TEXT NOT NULL
                );
                """
            )

    def create_project(
        self,
        *,
        project_id: str,
        demo_token: str,
        session_id: str,
        provider: str,
        db_path: str,
        rules: list[str],
        file_sha256: str,
        logical_sha256: str,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO projects (
                    project_id, demo_token, session_id, provider, db_path, rules_json,
                    file_sha256, logical_sha256, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    project_id,
                    demo_token,
                    session_id,
                    provider,
                    db_path,
                    json.dumps(rules),
                    file_sha256,
                    logical_sha256,
                    utc_now(),
                ),
            )

    def count_projects(self, demo_token: str | None = None) -> int:
        with self._connect() as conn:
            if demo_token is None:
                row = conn.execute("SELECT COUNT(*) AS n FROM projects").fetchone()
            else:
                row = conn.execute(
                    "SELECT COUNT(*) AS n FROM projects WHERE demo_token = ?",
                    (demo_token,),
                ).fetchone()
        return int(row["n"])

    def count_migrations(self, project_id: str) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS n FROM migrations WHERE project_id = ?",
                (project_id,),
            ).fetchone()
        return int(row["n"])

    def get_project(self, project_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM projects WHERE project_id = ?", (project_id,)
            ).fetchone()
        if row is None:
            return None
        data = dict(row)
        data["rules"] = json.loads(data.pop("rules_json"))
        return data

    def update_project_hashes(
        self, project_id: str, *, file_sha256: str, logical_sha256: str
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE projects SET file_sha256 = ?, logical_sha256 = ?
                WHERE project_id = ?
                """,
                (file_sha256, logical_sha256, project_id),
            )

    def add_rule(self, project_id: str, rule: str) -> list[str]:
        project = self.get_project(project_id)
        if project is None:
            raise KeyError(project_id)
        rules = list(project["rules"])
        if rule not in rules:
            rules.append(rule)
        with self._connect() as conn:
            conn.execute(
                "UPDATE projects SET rules_json = ? WHERE project_id = ?",
                (json.dumps(rules), project_id),
            )
        return rules

    def save_migration(
        self,
        *,
        migration_id: str,
        project_id: str,
        fixture_id: str | None,
        up_sql: str,
        down_sql: str,
        report: dict[str, Any],
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO migrations (
                    migration_id, project_id, fixture_id, up_sql, down_sql,
                    report_json, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    migration_id,
                    project_id,
                    fixture_id,
                    up_sql,
                    down_sql,
                    json.dumps(report),
                    utc_now(),
                ),
            )

    def get_migration(self, migration_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM migrations WHERE migration_id = ?", (migration_id,)
            ).fetchone()
        if row is None:
            return None
        data = dict(row)
        data["report"] = json.loads(data.pop("report_json"))
        return data

    def create_approval(
        self, *, approval_id: str, project_id: str, migration_id: str, tool_name: str
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO approvals (
                    approval_id, project_id, migration_id, tool_name, status, created_at
                ) VALUES (?, ?, ?, ?, 'pending', ?)
                """,
                (approval_id, project_id, migration_id, tool_name, utc_now()),
            )

    def get_approval(self, approval_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM approvals WHERE approval_id = ?", (approval_id,)
            ).fetchone()
        if row is None:
            return None
        data = dict(row)
        if data.get("result_json"):
            data["result"] = json.loads(data["result_json"])
        else:
            data["result"] = None
        return data

    def claim_approval(self, approval_id: str, decision: str) -> dict[str, Any] | None:
        """Move pending -> decided exactly once. Return the row if this caller won."""

        with self._connect() as conn:
            cur = conn.execute(
                """
                UPDATE approvals
                SET status = 'decided', decision = ?, decided_at = ?
                WHERE approval_id = ? AND status = 'pending'
                """,
                (decision, utc_now(), approval_id),
            )
            if cur.rowcount != 1:
                return None
            row = conn.execute(
                "SELECT * FROM approvals WHERE approval_id = ?", (approval_id,)
            ).fetchone()
        return dict(row) if row else None

    def finish_approval(self, approval_id: str, result: dict[str, Any]) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE approvals SET status = 'complete', result_json = ?
                WHERE approval_id = ?
                """,
                (json.dumps(result), approval_id),
            )

    def add_receipt(self, receipt: dict[str, Any]) -> dict[str, Any]:
        with self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO receipts (
                    project_id, migration_id, decision, mode, session_id, run_id,
                    thread_id, approval_id, provider, model, file_sha256_before,
                    file_sha256_after, logical_sha256_before, logical_sha256_after,
                    file_unchanged, openminion_ids, note, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    receipt["project_id"],
                    receipt["migration_id"],
                    receipt["decision"],
                    receipt["mode"],
                    receipt["session_id"],
                    receipt["run_id"],
                    receipt["thread_id"],
                    receipt["approval_id"],
                    receipt["provider"],
                    receipt.get("model"),
                    receipt["file_sha256_before"],
                    receipt["file_sha256_after"],
                    receipt["logical_sha256_before"],
                    receipt["logical_sha256_after"],
                    1 if receipt["file_unchanged"] else 0,
                    1 if receipt["openminion_ids"] else 0,
                    receipt.get("note") or "",
                    utc_now(),
                ),
            )
            receipt_id = int(cur.lastrowid)
            row = conn.execute("SELECT * FROM receipts WHERE id = ?", (receipt_id,)).fetchone()
        return _receipt_out(row)

    def receipts_for(self, project_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM receipts WHERE project_id = ? ORDER BY id",
                (project_id,),
            ).fetchall()
        return [_receipt_out(row) for row in rows]

    def add_trace(
        self, *, project_id: str, migration_id: str | None, kind: str, payload: dict[str, Any]
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO traces (project_id, migration_id, kind, payload_json, created_at)
                VALUES (?, ?, ?, ?, ?)
                """,
                (project_id, migration_id, kind, json.dumps(payload), utc_now()),
            )

    def traces_for(self, project_id: str) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                """
                SELECT id, project_id, migration_id, kind, payload_json, created_at
                FROM traces WHERE project_id = ? ORDER BY id
                """,
                (project_id,),
            ).fetchall()
        result = []
        for row in rows:
            item = dict(row)
            item["payload"] = json.loads(item.pop("payload_json"))
            result.append(item)
        return result


def _receipt_out(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["file_unchanged"] = bool(data["file_unchanged"])
    data["openminion_ids"] = bool(data["openminion_ids"])
    return data

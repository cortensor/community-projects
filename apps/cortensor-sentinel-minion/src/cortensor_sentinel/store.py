"""SQLite persistence layer for CortensorSentinel telemetry, incident verdicts, and failover audit trails."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from .models import EndpointProbeResult, FailoverPlan, IncidentVerdict


class SentinelStore:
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
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS endpoint_probes (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    url TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    reachable INTEGER NOT NULL,
                    http_status INTEGER NOT NULL,
                    latency_ms REAL NOT NULL,
                    block_or_version TEXT NOT NULL,
                    chain_id_match INTEGER NOT NULL,
                    severity TEXT NOT NULL,
                    evidence_sha256 TEXT NOT NULL,
                    checked_at_utc TEXT NOT NULL,
                    error TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS incident_verdicts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    target_name TEXT NOT NULL,
                    severity TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    recommended_action TEXT NOT NULL,
                    evidence_sha256 TEXT NOT NULL,
                    created_at_utc TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
                );

                CREATE TABLE IF NOT EXISTS failover_plans (
                    incident_id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    degraded_endpoint TEXT NOT NULL,
                    backup_endpoint TEXT NOT NULL,
                    reason TEXT NOT NULL,
                    evidence_sha256 TEXT NOT NULL,
                    operator_approved INTEGER NOT NULL,
                    staged_path TEXT NOT NULL,
                    created_at_utc TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS run_receipts (
                    run_id TEXT PRIMARY KEY,
                    session_id TEXT NOT NULL,
                    provider_label TEXT NOT NULL,
                    model_name TEXT NOT NULL,
                    receipt_json TEXT NOT NULL,
                    created_at_utc TEXT DEFAULT (strftime('%Y-%m-%dT%H:%M:%SZ', 'now'))
                );
                """
            )

    def save_probe(self, run_id: str, probe: EndpointProbeResult) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO endpoint_probes (
                    run_id, name, url, kind, reachable, http_status, latency_ms,
                    block_or_version, chain_id_match, severity, evidence_sha256, checked_at_utc, error
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    probe.name,
                    probe.url,
                    probe.kind,
                    int(probe.reachable),
                    probe.http_status,
                    probe.latency_ms,
                    probe.block_or_version,
                    int(probe.chain_id_match),
                    probe.severity,
                    probe.evidence_sha256,
                    probe.checked_at_utc,
                    probe.error,
                ),
            )

    def save_verdict(self, run_id: str, verdict: IncidentVerdict) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO incident_verdicts (
                    run_id, target_name, severity, summary, recommended_action, evidence_sha256
                ) VALUES (?, ?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    verdict.target_name,
                    verdict.severity,
                    verdict.summary,
                    verdict.recommended_action,
                    verdict.evidence_sha256,
                ),
            )

    def save_failover(self, run_id: str, plan: FailoverPlan) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO failover_plans (
                    incident_id, run_id, degraded_endpoint, backup_endpoint,
                    reason, evidence_sha256, operator_approved, staged_path, created_at_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    plan.incident_id,
                    run_id,
                    plan.degraded_endpoint,
                    plan.backup_endpoint,
                    plan.reason,
                    plan.evidence_sha256,
                    int(plan.operator_approved),
                    plan.staged_path,
                    plan.created_at_utc,
                ),
            )

    def save_receipt(
        self,
        run_id: str,
        session_id: str,
        provider_label: str,
        model_name: str,
        receipt_payload: dict[str, Any],
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT OR REPLACE INTO run_receipts (
                    run_id, session_id, provider_label, model_name, receipt_json
                ) VALUES (?, ?, ?, ?, ?)
                """,
                (
                    run_id,
                    session_id,
                    provider_label,
                    model_name,
                    json.dumps(receipt_payload, ensure_ascii=True, sort_keys=True),
                ),
            )

    def recent_probes(self, limit: int = 12) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM endpoint_probes ORDER BY id DESC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()
        return [dict(row) for row in rows]

    def recent_verdicts(self, limit: int = 12) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM incident_verdicts ORDER BY id DESC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()
        return [dict(row) for row in rows]

    def recent_receipts(self, limit: int = 10) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT receipt_json FROM run_receipts ORDER BY created_at_utc DESC LIMIT ?",
                (max(1, int(limit)),),
            ).fetchall()
        return [json.loads(row["receipt_json"]) for row in rows]

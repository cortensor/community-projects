"""Read OpenMinion's durable policy telemetry and correlate argument traces."""

from __future__ import annotations

import json
import sqlite3
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openminion.modules.policy.constants import POLICY_RISK_ORDER


@dataclass
class DecisionRecord:
    """One row of OpenMinion's ``policy_decisions`` table."""

    decision_id: str
    tool: str
    method: str
    decision: str
    reason_code: str
    risk_spec: dict[str, Any]
    session_id: str
    agent_id: str
    invocation_id: str
    invocation_hash: str
    created_at: str


@dataclass
class LoggedInvocation:
    """One logical tool invocation, deduplicating approval ledger rows."""

    tool: str
    method: str
    invocation_id: str
    invocation_hash: str
    decisions: list[str] = field(default_factory=list)
    final_decision: str = ""
    reason_codes: list[str] = field(default_factory=list)
    risk_spec: dict[str, Any] = field(default_factory=dict)
    args: dict[str, Any] | None = None
    args_matched: bool = False

    @property
    def key(self) -> str:
        return self.tool if self.method in ("", "default") else f"{self.tool}.{self.method}"


@dataclass
class ObservedInvocation:
    """Aggregated view of one tool as actually exercised in a workflow run."""

    tool: str
    method: str = "default"
    count: int = 0
    risk_class: str = ""
    risk_spec: dict[str, Any] = field(default_factory=dict)
    decisions: list[str] = field(default_factory=list)
    reason_codes: list[str] = field(default_factory=list)
    args_samples: list[dict[str, Any]] = field(default_factory=list)
    invocations: list[LoggedInvocation] = field(default_factory=list)

    @property
    def key(self) -> str:
        return self.tool if self.method in ("", "default") else f"{self.tool}.{self.method}"


def _row_factory(cursor: sqlite3.Cursor, row: tuple) -> dict[str, Any]:
    return {col[0]: row[idx] for idx, col in enumerate(cursor.description)}


def _escape_like(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def read_policy_db(
    db_path: str | Path,
    *,
    session_id: str | None = None,
    agent_id: str | None = None,
) -> list[DecisionRecord]:
    """Read ``policy_decisions`` rows in chronological order.

    OpenMinion rewrites the stored session id to ``<session>::conv:<session>:…``,
    so exact filtering misses every row. Match either the raw id or that prefix.
    """
    path = Path(db_path)
    if not path.exists():
        return []
    conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    conn.row_factory = _row_factory
    try:
        table_exists = conn.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name='policy_decisions'"
        ).fetchone()
        if not table_exists:
            return []
        clauses: list[str] = []
        params: list[Any] = []
        if session_id:
            clauses.append("(session_id = ? OR session_id LIKE ? ESCAPE '\\')")
            params.extend([session_id, f"{_escape_like(session_id)}::%"])
        if agent_id:
            clauses.append("agent_id = ?")
            params.append(agent_id)
        where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        rows = conn.execute(
            f"""
            SELECT decision_id, tool, method, decision, reason_code, risk_spec_json,
                   session_id, agent_id, invocation_id, invocation_hash, created_at
            FROM policy_decisions
            {where}
            ORDER BY created_at ASC, rowid ASC
            """,
            params,
        ).fetchall()
    finally:
        conn.close()

    records: list[DecisionRecord] = []
    for row in rows:
        raw_spec = row.get("risk_spec_json") or "{}"
        try:
            risk_spec = json.loads(raw_spec)
        except (json.JSONDecodeError, TypeError):
            risk_spec = {}
        records.append(
            DecisionRecord(
                decision_id=str(row.get("decision_id") or ""),
                tool=str(row.get("tool") or ""),
                method=str(row.get("method") or "default"),
                decision=str(row.get("decision") or ""),
                reason_code=str(row.get("reason_code") or ""),
                risk_spec=risk_spec if isinstance(risk_spec, dict) else {},
                session_id=str(row.get("session_id") or ""),
                agent_id=str(row.get("agent_id") or ""),
                invocation_id=str(row.get("invocation_id") or ""),
                invocation_hash=str(row.get("invocation_hash") or ""),
                created_at=str(row.get("created_at") or ""),
            )
        )
    return records


def read_trace_jsonl(path: str | Path) -> list[dict[str, Any]]:
    """Read shrinkray's argument-level trace rows in file order."""
    trace_path = Path(path)
    if not trace_path.exists():
        return []
    rows: list[dict[str, Any]] = []
    for line in trace_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            payload = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(payload, dict):
            rows.append(payload)
    return rows


def _risk_rank(spec: dict[str, Any]) -> int:
    return POLICY_RISK_ORDER.get(str(spec.get("risk_class") or "").lower(), -1)


def _max_risk_spec(specs: list[dict[str, Any]]) -> dict[str, Any]:
    if not specs:
        return {}
    return dict(max(specs, key=_risk_rank))


def build_invocations(
    records: list[DecisionRecord],
    trace_rows: list[dict[str, Any]],
    *,
    session_id: str | None = None,
) -> list[LoggedInvocation]:
    """Build one logical invocation per distinct ledger invocation id.

    OpenMinion writes two rows for a human-approved invocation (the confirmation
    request and the eventual allow); both belong to one invocation. Arguments
    are then correlated FIFO by invocation hash within each ``(tool, method)``.
    """
    grouped: dict[str, list[DecisionRecord]] = {}
    order: list[str] = []
    anonymous = 0
    for record in records:
        if not record.tool:
            continue
        invocation_key = record.invocation_id
        if not invocation_key:
            anonymous += 1
            invocation_key = f"__anonymous_{anonymous}"
        if invocation_key not in grouped:
            grouped[invocation_key] = []
            order.append(invocation_key)
        grouped[invocation_key].append(record)

    invocations: list[LoggedInvocation] = []
    for invocation_key in order:
        rows = grouped[invocation_key]
        first = rows[0]
        decisions = [row.decision for row in rows if row.decision]
        invocations.append(
            LoggedInvocation(
                tool=first.tool,
                method=first.method or "default",
                invocation_id=first.invocation_id or invocation_key,
                invocation_hash=first.invocation_hash,
                decisions=decisions,
                final_decision=decisions[-1] if decisions else "",
                reason_codes=[row.reason_code for row in rows if row.reason_code],
                risk_spec=_max_risk_spec([row.risk_spec for row in rows]),
            )
        )

    usable_trace: list[dict[str, Any]] = []
    for row in trace_rows:
        if session_id and row.get("session_id") and row.get("session_id") != session_id:
            continue
        usable_trace.append(row)

    by_pair: dict[tuple[str, str], list[dict[str, Any]]] = {}
    for row in usable_trace:
        tool = str(row.get("tool") or "")
        method = str(row.get("method") or "default")
        if tool:
            by_pair.setdefault((tool, method), []).append(row)

    consumed: set[int] = set()
    for invocation in invocations:
        candidates = by_pair.get((invocation.tool, invocation.method or "default"), [])
        for row in sorted(candidates, key=lambda item: float(item.get("ts") or 0.0)):
            row_id = id(row)
            if row_id in consumed:
                continue
            hashes = row.get("invocation_hashes")
            if not isinstance(hashes, list) or not hashes:
                legacy = row.get("invocation_hash")
                hashes = [legacy] if legacy else []
            if invocation.invocation_hash and invocation.invocation_hash in hashes:
                consumed.add(row_id)
                args = row.get("args")
                if isinstance(args, dict):
                    invocation.args = dict(args)
                invocation.args_matched = True
                break
    return invocations


def aggregate_observations(invocations: list[LoggedInvocation]) -> list[ObservedInvocation]:
    """Collapse logical invocations into one observation per distinct tool."""
    by_key: dict[str, ObservedInvocation] = {}
    for invocation in invocations:
        if not invocation.tool:
            continue
        probe = ObservedInvocation(tool=invocation.tool, method=invocation.method or "default")
        obs = by_key.setdefault(probe.key, probe)
        obs.count += 1
        obs.invocations.append(invocation)
        if invocation.final_decision:
            obs.decisions.append(invocation.final_decision)
        obs.reason_codes.extend(invocation.reason_codes)
        if invocation.args_matched and isinstance(invocation.args, dict):
            obs.args_samples.append(dict(invocation.args))
        specs = [item.risk_spec for item in obs.invocations if item.risk_spec]
        obs.risk_spec = _max_risk_spec(specs)
        obs.risk_class = str(obs.risk_spec.get("risk_class") or "") if obs.risk_spec else ""
    return sorted(by_key.values(), key=lambda item: item.key)

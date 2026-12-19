from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from shrinkray.trace import DecisionRecord, LoggedInvocation


def make_policy_db(path: Path, rows: list[dict]) -> None:
    conn = sqlite3.connect(path)
    conn.execute(
        """
        CREATE TABLE policy_decisions (
            decision_id TEXT PRIMARY KEY,
            trace_id TEXT, session_id TEXT, agent_id TEXT, invocation_id TEXT,
            tool TEXT, method TEXT, decision TEXT NOT NULL, matched_grant_id TEXT,
            reason_code TEXT, approval_id TEXT, invocation_hash TEXT,
            risk_spec_json TEXT NOT NULL, created_at TEXT NOT NULL
        )
        """
    )
    for idx, row in enumerate(rows):
        conn.execute(
            """
            INSERT INTO policy_decisions (
                decision_id, trace_id, session_id, agent_id, invocation_id,
                tool, method, decision, reason_code, invocation_hash,
                risk_spec_json, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                row.get("decision_id", f"d{idx}"),
                row.get("trace_id", "t"),
                row.get("session_id", "s1"),
                row.get("agent_id", "agent"),
                row.get("invocation_id", f"inv{idx}"),
                row["tool"],
                row.get("method", "default"),
                row.get("decision", "allow"),
                row.get("reason_code", "READ_ONLY_ALLOW"),
                row.get("invocation_hash", f"h{idx}"),
                json.dumps(row.get("risk_spec", {"risk_class": "read"})),
                row.get("created_at", f"2026-12-11T00:00:{idx:02d}Z"),
            ),
        )
    conn.commit()
    conn.close()


def record(
    tool: str,
    *,
    invocation_id: str,
    decision: str = "allow",
    risk_class: str = "read",
    invocation_hash: str = "h",
    created_at: str = "2026-12-11T00:00:00Z",
) -> DecisionRecord:
    return DecisionRecord(
        decision_id=f"d-{invocation_id}-{decision}-{created_at}",
        tool=tool,
        method="default",
        decision=decision,
        reason_code="READ_ONLY_ALLOW" if decision == "allow" else "DEFAULT_CONFIRM",
        risk_spec={"risk_class": risk_class},
        session_id="s1",
        agent_id="agent",
        invocation_id=invocation_id,
        invocation_hash=invocation_hash,
        created_at=created_at,
    )


def invocation(
    tool: str,
    *,
    risk_class: str = "read",
    final: str = "allow",
    decisions: list[str] | None = None,
    invocation_id: str | None = None,
    args: dict | None = None,
) -> LoggedInvocation:
    decisions = decisions if decisions is not None else [final]
    return LoggedInvocation(
        tool=tool,
        method="default",
        invocation_id=invocation_id or f"inv-{tool}",
        invocation_hash=f"h-{tool}",
        decisions=decisions,
        final_decision=final,
        reason_codes=["READ_ONLY_ALLOW"],
        risk_spec={"risk_class": risk_class},
        args=args,
        args_matched=args is not None,
    )

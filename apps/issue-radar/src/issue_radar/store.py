"""Durable run memory.

The store is the workflow's memory of record. It is deliberately independent
from the model session: if a session is lost, the store still knows which
issues were triaged for which issue revision, so a re-run is incremental rather
than repetitive. This also makes the demo idempotent.
"""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Iterator

from .models import (
    ApprovalEvent,
    IssueSnapshot,
    Proposal,
    RunRecord,
    StoredDecision,
    TriageDecision,
    utc_now,
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS issues (
    repo TEXT NOT NULL,
    number INTEGER NOT NULL,
    title TEXT NOT NULL,
    url TEXT NOT NULL,
    state TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    labels_json TEXT NOT NULL,
    fetched_at TEXT NOT NULL,
    PRIMARY KEY (repo, number)
);
CREATE TABLE IF NOT EXISTS decisions (
    repo TEXT NOT NULL,
    number INTEGER NOT NULL,
    issue_updated_at TEXT NOT NULL,
    issue_title TEXT NOT NULL,
    decision_json TEXT NOT NULL,
    decided_at TEXT NOT NULL,
    run_id TEXT NOT NULL,
    source TEXT NOT NULL,
    PRIMARY KEY (repo, number, issue_updated_at)
);
CREATE TABLE IF NOT EXISTS runs (
    run_id TEXT PRIMARY KEY,
    repo TEXT NOT NULL,
    kind TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    status TEXT NOT NULL,
    model TEXT,
    session_id TEXT,
    payload_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS release_notes (
    repo TEXT NOT NULL,
    version TEXT NOT NULL,
    generated_at TEXT NOT NULL,
    markdown TEXT NOT NULL,
    run_id TEXT NOT NULL,
    PRIMARY KEY (repo, version)
);
CREATE TABLE IF NOT EXISTS proposals (
    proposal_id TEXT PRIMARY KEY,
    repo TEXT NOT NULL,
    number INTEGER NOT NULL,
    issue_updated_at TEXT NOT NULL DEFAULT '',
    issue_title TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL,
    payload_json TEXT NOT NULL,
    rationale TEXT NOT NULL DEFAULT '',
    status TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    decided_at TEXT NOT NULL DEFAULT '',
    approval_id TEXT NOT NULL DEFAULT '',
    run_id TEXT NOT NULL DEFAULT ''
);
CREATE TABLE IF NOT EXISTS approvals (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    approval_id TEXT NOT NULL,
    tool TEXT NOT NULL,
    proposal_id TEXT NOT NULL DEFAULT '',
    decision TEXT NOT NULL,
    reason TEXT NOT NULL DEFAULT '',
    operator TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS decisions_repo ON decisions (repo, number, decided_at);
CREATE INDEX IF NOT EXISTS proposals_repo ON proposals (repo, number, status);
CREATE INDEX IF NOT EXISTS approvals_tool ON approvals (tool, created_at);
"""


class Store:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self._connect() as conn:
            conn.executescript(SCHEMA)

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.path)
        conn.row_factory = sqlite3.Row
        try:
            yield conn
            conn.commit()
        finally:
            conn.close()

    # -- issues --------------------------------------------------------
    def upsert_issues(self, issues: list[IssueSnapshot]) -> None:
        with self._connect() as conn:
            conn.executemany(
                "INSERT INTO issues (repo, number, title, url, state, updated_at, "
                "labels_json, fetched_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(repo, number) DO UPDATE SET title=excluded.title, "
                "url=excluded.url, state=excluded.state, updated_at=excluded.updated_at, "
                "labels_json=excluded.labels_json, fetched_at=excluded.fetched_at",
                [
                    (
                        issue.repo,
                        issue.number,
                        issue.title,
                        issue.url,
                        issue.state,
                        issue.updated_at,
                        json.dumps(issue.labels, ensure_ascii=False),
                        issue.fetched_at,
                    )
                    for issue in issues
                ],
            )

    def known_issue_numbers(self, repo: str) -> set[int]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT number FROM issues WHERE repo = ?", (repo,)
            ).fetchall()
        return {row["number"] for row in rows}

    # -- decisions -----------------------------------------------------
    def latest_decision(self, repo: str, number: int) -> StoredDecision | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM decisions WHERE repo = ? AND number = ? "
                "ORDER BY decided_at DESC LIMIT 1",
                (repo, number),
            ).fetchone()
        return self._row_to_decision(row) if row else None

    def is_current(self, issue: IssueSnapshot) -> bool:
        latest = self.latest_decision(issue.repo, issue.number)
        return bool(latest and latest.issue_updated_at == issue.updated_at)

    def record_decision(
        self,
        issue: IssueSnapshot,
        decision: TriageDecision,
        *,
        run_id: str,
        source: str = "model",
    ) -> StoredDecision:
        decided_at = utc_now()
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO decisions (repo, number, issue_updated_at, "
                "issue_title, decision_json, decided_at, run_id, source) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    issue.repo,
                    issue.number,
                    issue.updated_at,
                    issue.title,
                    decision.model_dump_json(),
                    decided_at,
                    run_id,
                    source,
                ),
            )
        return StoredDecision(
            repo=issue.repo,
            number=issue.number,
            issue_updated_at=issue.updated_at,
            issue_title=issue.title,
            decision=decision,
            decided_at=decided_at,
            run_id=run_id,
            source=source,  # type: ignore[arg-type]
        )

    def decisions_for(self, repo: str) -> dict[int, StoredDecision]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT d.* FROM decisions d JOIN ("
                "  SELECT number, MAX(decided_at) AS latest FROM decisions "
                "  WHERE repo = ? GROUP BY number"
                ") m ON d.number = m.number AND d.decided_at = m.latest "
                "WHERE d.repo = ?",
                (repo, repo),
            ).fetchall()
        return {row["number"]: self._row_to_decision(row) for row in rows}

    def pending(self, repo: str, issues: list[IssueSnapshot]) -> list[IssueSnapshot]:
        return [issue for issue in issues if not self.is_current(issue)]

    def triaged_since(self, repo: str, since: str) -> list[StoredDecision]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM decisions WHERE repo = ? AND decided_at >= ? "
                "ORDER BY decided_at",
                (repo, since),
            ).fetchall()
        return [self._row_to_decision(row) for row in rows]

    # -- runs ----------------------------------------------------------
    def start_run(self, record: RunRecord) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO runs (run_id, repo, kind, started_at, status, "
                "model, session_id, payload_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    record.run_id,
                    record.repo,
                    record.kind,
                    record.started_at,
                    record.status,
                    record.model,
                    record.session_id,
                    record.model_dump_json(),
                ),
            )

    def finish_run(self, record: RunRecord) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE runs SET finished_at = ?, status = ?, payload_json = ? "
                "WHERE run_id = ?",
                (
                    record.finished_at,
                    record.status,
                    record.model_dump_json(),
                    record.run_id,
                ),
            )

    def last_run(self, repo: str, kind: str) -> RunRecord | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT payload_json FROM runs WHERE repo = ? AND kind = ? "
                "ORDER BY started_at DESC LIMIT 1",
                (repo, kind),
            ).fetchone()
        return RunRecord.model_validate_json(row["payload_json"]) if row else None

    def run_count(self, repo: str) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COUNT(*) AS c FROM runs WHERE repo = ?", (repo,)
            ).fetchone()
        return int(row["c"])

    # -- release notes -------------------------------------------------
    def save_release_notes(self, repo: str, version: str, markdown: str, run_id: str) -> None:
        with self._connect() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO release_notes (repo, version, generated_at, "
                "markdown, run_id) VALUES (?, ?, ?, ?, ?)",
                (repo, version, utc_now(), markdown, run_id),
            )

    def release_note_versions(self, repo: str) -> list[str]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT version FROM release_notes WHERE repo = ? ORDER BY generated_at",
                (repo,),
            ).fetchall()
        return [row["version"] for row in rows]

    # -- proposals (staged writes) -------------------------------------
    def stage_proposal(self, proposal: Proposal) -> Proposal:
        """Insert a staged proposal, or return the existing one.

        Idempotent by ``proposal_id`` (which hashes the issue revision and the
        payload). A proposal a human denied goes back to ``staged`` when a later
        run stages the same content again, so a fresh run asks again instead of
        silently staying denied forever. An applied proposal stays applied.
        """

        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM proposals WHERE proposal_id = ?", (proposal.proposal_id,)
            ).fetchone()
            if row is None:
                stored = proposal.model_copy(
                    update={"created_at": proposal.created_at or utc_now()}
                )
                conn.execute(
                    "INSERT INTO proposals (proposal_id, repo, number, issue_updated_at, "
                    "issue_title, kind, payload_json, rationale, status, reason, "
                    "created_at, decided_at, approval_id, run_id) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (
                        stored.proposal_id,
                        stored.repo,
                        stored.number,
                        stored.issue_updated_at,
                        stored.issue_title,
                        stored.kind,
                        json.dumps(stored.payload, ensure_ascii=False),
                        stored.rationale,
                        stored.status,
                        stored.reason,
                        stored.created_at,
                        stored.decided_at,
                        stored.approval_id,
                        stored.run_id,
                    ),
                )
                return stored
            existing = self._row_to_proposal(row)
            if existing.status == "denied":
                reopened = existing.model_copy(
                    update={
                        "status": "staged",
                        "reason": "",
                        "decided_at": "",
                        "approval_id": "",
                        "run_id": proposal.run_id or existing.run_id,
                    }
                )
                conn.execute(
                    "UPDATE proposals SET status = ?, reason = ?, decided_at = ?, "
                    "approval_id = ?, run_id = ? WHERE proposal_id = ?",
                    (
                        reopened.status,
                        reopened.reason,
                        reopened.decided_at,
                        reopened.approval_id,
                        reopened.run_id,
                        reopened.proposal_id,
                    ),
                )
                return reopened
            return existing

    def proposal(self, proposal_id: str) -> Proposal | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM proposals WHERE proposal_id = ?", (proposal_id,)
            ).fetchone()
        return self._row_to_proposal(row) if row else None

    def proposals_for(self, repo: str) -> list[Proposal]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM proposals WHERE repo = ? ORDER BY number, kind, proposal_id",
                (repo,),
            ).fetchall()
        return [self._row_to_proposal(row) for row in rows]

    def update_proposal(
        self,
        proposal_id: str,
        *,
        status: str,
        reason: str = "",
        approval_id: str = "",
    ) -> Proposal | None:
        existing = self.proposal(proposal_id)
        if existing is None:
            return None
        decided_at = utc_now() if status in {"applied", "denied"} else existing.decided_at
        updated = existing.model_copy(
            update={
                "status": status,
                "reason": reason or existing.reason,
                "decided_at": decided_at,
                "approval_id": approval_id or existing.approval_id,
            }
        )
        with self._connect() as conn:
            conn.execute(
                "UPDATE proposals SET status = ?, reason = ?, decided_at = ?, "
                "approval_id = ? WHERE proposal_id = ?",
                (
                    updated.status,
                    updated.reason,
                    updated.decided_at,
                    updated.approval_id,
                    updated.proposal_id,
                ),
            )
        return updated

    def proposal_counts(self, repo: str) -> dict[str, int]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT status, COUNT(*) AS c FROM proposals WHERE repo = ? GROUP BY status",
                (repo,),
            ).fetchall()
        return {row["status"]: int(row["c"]) for row in rows}

    # -- approval events (the approval_callback's answers) ------------
    def record_approval(
        self,
        *,
        approval_id: str,
        tool: str,
        proposal_id: str = "",
        decision: str = "deny",
        reason: str = "",
        operator: str = "",
    ) -> ApprovalEvent:
        event = ApprovalEvent(
            approval_id=approval_id,
            tool=tool,
            proposal_id=proposal_id,
            decision=decision,  # type: ignore[arg-type]
            reason=reason,
            operator=operator,
            created_at=utc_now(),
        )
        with self._connect() as conn:
            conn.execute(
                "INSERT INTO approvals (approval_id, tool, proposal_id, decision, "
                "reason, operator, created_at) VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    event.approval_id,
                    event.tool,
                    event.proposal_id,
                    event.decision,
                    event.reason,
                    event.operator,
                    event.created_at,
                ),
            )
        return event

    def approval(self, approval_id: str) -> ApprovalEvent | None:
        if not approval_id:
            return None
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM approvals WHERE approval_id = ? ORDER BY id DESC LIMIT 1",
                (approval_id,),
            ).fetchone()
        if row is None:
            return None
        return ApprovalEvent(
            approval_id=row["approval_id"],
            tool=row["tool"],
            proposal_id=row["proposal_id"],
            decision=row["decision"],
            reason=row["reason"],
            operator=row["operator"],
            created_at=row["created_at"],
        )

    def approvals(self, *, limit: int = 200) -> list[ApprovalEvent]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT * FROM approvals ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
        return [
            ApprovalEvent(
                approval_id=row["approval_id"],
                tool=row["tool"],
                proposal_id=row["proposal_id"],
                decision=row["decision"],
                reason=row["reason"],
                operator=row["operator"],
                created_at=row["created_at"],
            )
            for row in rows
        ]

    # -- helpers -------------------------------------------------------
    @staticmethod
    def _row_to_proposal(row: sqlite3.Row) -> Proposal:
        return Proposal(
            proposal_id=row["proposal_id"],
            repo=row["repo"],
            number=row["number"],
            issue_updated_at=row["issue_updated_at"],
            issue_title=row["issue_title"],
            kind=row["kind"],
            payload=json.loads(row["payload_json"] or "{}"),
            rationale=row["rationale"],
            status=row["status"],
            reason=row["reason"],
            created_at=row["created_at"],
            decided_at=row["decided_at"],
            approval_id=row["approval_id"],
            run_id=row["run_id"],
        )

    @staticmethod
    def _row_to_decision(row: sqlite3.Row) -> StoredDecision:
        return StoredDecision(
            repo=row["repo"],
            number=row["number"],
            issue_updated_at=row["issue_updated_at"],
            issue_title=row["issue_title"],
            decision=TriageDecision.model_validate_json(row["decision_json"]),
            decided_at=row["decided_at"],
            run_id=row["run_id"],
            source=row["source"],
        )

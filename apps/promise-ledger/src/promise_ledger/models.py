"""Pydantic data models for Promise Ledger. Zero OpenMinion imports."""

from __future__ import annotations

from datetime import date
from typing import Literal

from pydantic import BaseModel, Field

OpKind = Literal["new", "move", "done", "drop", "restate"]
BoardFlag = Literal["CONFLICT", "OVERDUE", "MOVED", "SILENT"]
AttributionVerdict = Literal[
    "consistent",
    "store_divergent",
    "context_missing",
    "model_divergent",
]


class Note(BaseModel):
    """Normalized meeting note with explicit front-matter date."""

    note_id: str
    meeting_date: date
    sha256: str
    text: str


class CommitmentOp(BaseModel):
    """Single candidate commitment mutation proposed by the extraction agent."""

    op: OpKind
    commitment_ref: str | None = None
    subject: str = Field(max_length=120)
    owner_role: str = Field(max_length=40)
    due: date | None = None
    source_quote: str = Field(max_length=300)


class Changeset(BaseModel):
    """Structured output returned by the extraction agent for one note."""

    note_id: str
    ops: list[CommitmentOp] = Field(default_factory=list, max_length=20)


class PlannedOp(BaseModel):
    """Deterministic reconciliation decision for a proposed CommitmentOp."""

    op: CommitmentOp
    disposition: Literal["accept", "reject", "needs_human"]
    reason: str
    resolved_commitment_id: str | None = None
    span: tuple[int, int] | None = None
    prev_due: date | None = None


class ReconcilePlan(BaseModel):
    """Full reconciliation result for a single note changeset."""

    note_id: str
    note_sha256: str
    plan_hash: str
    base_seq: int = 0
    items: list[PlannedOp] = Field(default_factory=list)


class LedgerEvent(BaseModel):
    """Immutable event stored in the SQLite ledger."""

    event_id: str
    run_id: str
    note_id: str
    note_sha256: str
    op: OpKind
    commitment_id: str
    subject: str
    owner_role: str
    due: date | None = None
    prev_due: date | None = None
    source_quote: str
    provider: str
    model: str
    approved_at: str


class Commitment(BaseModel):
    """Current folded state of a commitment derived strictly from LedgerEvents."""

    commitment_id: str
    subject: str
    owner_role: str
    due: date | None = None
    status: Literal["open", "done", "dropped"] = "open"
    due_history: list[tuple[date, str]] = Field(default_factory=list)
    last_mentioned: str
    restated_dues: list[tuple[date, str]] = Field(default_factory=list)
    evidence_by_event: dict[str, tuple[str, str, str]] = Field(default_factory=dict)


class Evidence(BaseModel):
    """Verbatim source quote backing a board flag."""

    note_id: str
    quote: str
    note_sha256: str


class BoardItem(BaseModel):
    """Single actionable item on the deterministic commitment board."""

    commitment_id: str
    flag: BoardFlag
    headline: str
    owner_role: str
    due: date | None = None
    evidence: list[Evidence] = Field(min_length=1)


class Board(BaseModel):
    """Complete deterministic board computed as of an explicit date."""

    as_of: date
    note_count: int
    open_count: int
    items: list[BoardItem] = Field(default_factory=list)


class RecallAnswer(BaseModel):
    """Structured output for layer-3 memory attribution recall turns."""

    due: date | None = None


class AttributionRow(BaseModel):
    """Three-layer comparison: ledger vs memory store vs turn context vs model."""

    commitment_id: str
    ledger_due: date | None = None
    store_active_dues: list[date | None] = Field(default_factory=list)
    turn_memory_record_count: int | None = None
    turn_memory_truncated: bool | None = None
    model_due: date | None = None
    verdict: AttributionVerdict

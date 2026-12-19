"""Typed data model for TriageMinion.

All issue data in this project is synthetic.  The schemas are deliberately
small and strict so that a model-backed OpenMinion run can be validated with
Pydantic instead of trusting free-form text.
"""

from __future__ import annotations

from datetime import datetime, timezone
from enum import StrEnum
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator


class Category(StrEnum):
    BUG = "bug"
    FEATURE = "feature"
    QUESTION = "question"
    DOCUMENTATION = "documentation"
    OTHER = "other"


class Severity(StrEnum):
    CRITICAL = "critical"
    HIGH = "high"
    MEDIUM = "medium"
    LOW = "low"


class ApprovalState(StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class IssueRecord(BaseModel):
    """One synthetic issue report loaded from the local inbox."""

    model_config = ConfigDict(extra="forbid")

    issue_id: str = Field(min_length=1)
    title: str = Field(min_length=1)
    body: str = Field(min_length=1)
    reporter: str = "synthetic-user"
    labels: list[str] = Field(default_factory=list)

    @field_validator("issue_id", "title", "body")
    @classmethod
    def _strip_required_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("value must not be blank")
        return value


class InvalidIssue(BaseModel):
    """An issue that could not be processed, with the reason recorded."""

    source_file: str
    error: str


class QuarantineKind(StrEnum):
    INVALID_ISSUE = "invalid_issue"
    CLASSIFICATION_FAILURE = "classification_failure"


class QuarantineRecord(BaseModel):
    """Durable record written to ``data/quarantine/`` for a failed issue.

    A quarantined issue never crashes a scan and never reaches the
    approval gate; a human can inspect the record and fix the input.
    """

    source_file: str
    issue_id: str | None = None
    kind: QuarantineKind
    error: str
    detected_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))


class TriageDecision(BaseModel):
    """Structured classification returned by the classifier.

    On the real-model path the model replies in free text; the JSON
    object is extracted and validated against this schema locally
    (``triageminion.parse``), because the SDK's ``output_type``
    mechanism does not deliver schema-shaped output on the Ollama
    preset (finding K2).
    """

    model_config = ConfigDict(extra="forbid")

    category: Category
    severity: Severity
    summary: str = Field(min_length=1)
    duplicate_of: str | None = None
    duplicate_confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    reply_draft: str = Field(min_length=1)
    rationale: str = Field(min_length=1)


class DuplicateCandidate(BaseModel):
    issue_id: str
    title: str
    similarity: float = Field(ge=0.0, le=1.0)
    reason: str


class TriageProposal(BaseModel):
    """A decision staged behind the human approval gate."""

    issue: IssueRecord
    decision: TriageDecision
    duplicate_candidates: list[DuplicateCandidate] = Field(default_factory=list)
    state: ApprovalState = ApprovalState.PENDING
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    source_file: str | None = None


class OutboxRecord(BaseModel):
    """A finalized, approved local outbox record.  Nothing is sent externally."""

    proposal: TriageProposal
    finalized_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))
    final_state: ApprovalState


class ScanSummary(BaseModel):
    scanned_files: int = 0
    valid_issues: int = 0
    invalid_issues: list[InvalidIssue] = Field(default_factory=list)
    classification_errors: list[InvalidIssue] = Field(default_factory=list)
    quarantined: list[str] = Field(default_factory=list)
    proposals_written: list[str] = Field(default_factory=list)
    restaged_changed: list[str] = Field(default_factory=list)
    approved_written: list[str] = Field(default_factory=list)
    rejected_written: list[str] = Field(default_factory=list)
    skipped_finalized: list[str] = Field(default_factory=list)
    changed_finalized: list[str] = Field(default_factory=list)


def issue_from_json_file(path: Path) -> IssueRecord:
    """Load and validate one JSON issue file."""

    return IssueRecord.model_validate_json(path.read_text(encoding="utf-8"))

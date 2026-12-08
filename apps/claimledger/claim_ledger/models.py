"""Pydantic models shared by the deterministic verifier and SDK output."""

from __future__ import annotations

from enum import Enum
import hashlib
import re

from pydantic import BaseModel, ConfigDict, Field


class VerdictStatus(str, Enum):
    SUPPORTED = "supported"
    CONTRADICTED = "contradicted"
    UNCERTAIN = "uncertain"


class EvidenceMode(str, Enum):
    LIVE = "live"
    REPLAY = "replay"


class EvidenceSentence(BaseModel):
    """One stable sentence record from an operator-supplied local snapshot."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    evidence_id: str = Field(min_length=1, pattern=r"^[A-Za-z0-9_.:-]+$")
    source_id: str = Field(min_length=1)
    sentence_index: int = Field(ge=0)
    text: str = Field(min_length=1)
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")


class SourceSnapshot(BaseModel):
    """A normalized snapshot, including a hash of its exact UTF-8 bytes."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    source_id: str = Field(min_length=1)
    path: str = Field(min_length=1)
    content_sha256: str = Field(pattern=r"^[0-9a-f]{64}$")
    sentences: tuple[EvidenceSentence, ...]


class AtomicClaim(BaseModel):
    """A model-extracted, deterministic-ID atomic claim."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    claim_id: str = Field(min_length=1, pattern=r"^C[0-9]{3}$")
    text: str = Field(min_length=1)
    source_hint: str | None = None


class ClaimVerdict(BaseModel):
    """Canonical final verdict. All decision fields come from Python tools."""

    model_config = ConfigDict(extra="forbid")

    claim_id: str = Field(min_length=1, pattern=r"^C[0-9]{3}$")
    claim: str = Field(min_length=1)
    status: VerdictStatus
    confidence: float = Field(ge=0.0, le=1.0)
    evidence_ids: list[str] = Field(default_factory=list)
    rationale: str = Field(min_length=1)
    checked_at: str = Field(min_length=1)
    evidence_mode: EvidenceMode


class AuditArtifact(BaseModel):
    """A complete, validated audit including source provenance."""

    model_config = ConfigDict(extra="forbid")

    schema_version: int = Field(default=1, ge=1)
    audit_id: str = Field(min_length=1)
    created_at: str = Field(min_length=1)
    session_id: str | None = None
    parent_audit_id: str | None = None
    original_claim: str = Field(min_length=1)
    evidence_mode: EvidenceMode
    model_run: bool
    sources: list[SourceSnapshot]
    claims: list[AtomicClaim]
    verdicts: list[ClaimVerdict]
    limitations: list[str] = Field(min_length=1)


class LedgerEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    claim_hash: str = Field(pattern=r"^[0-9a-f]{64}$")
    claim: str
    audit_id: str
    status: VerdictStatus
    confidence: float = Field(ge=0.0, le=1.0)
    checked_at: str
    evidence_mode: EvidenceMode


def claim_hash(text: str) -> str:
    """Hash normalized claim text for stable ledger deduplication."""

    normalized = re.sub(r"\s+", " ", text).strip().casefold().encode("utf-8")
    return hashlib.sha256(normalized).hexdigest()


def validate_audit(audit: AuditArtifact) -> AuditArtifact:
    """Apply cross-record checks that Pydantic field constraints cannot express."""

    if [claim.claim_id for claim in audit.claims] != ["C001"]:
        raise ValueError("single-claim audits must contain exactly C001")
    if [row.claim_id for row in audit.verdicts] != ["C001"]:
        raise ValueError("single-claim audits must contain exactly one verdict")
    if audit.verdicts[0].claim != audit.claims[0].text:
        raise ValueError("verdict claim does not match the extracted claim")
    if len({source.source_id for source in audit.sources}) != len(audit.sources):
        raise ValueError("source IDs must be unique")
    for source in audit.sources:
        ids = [row.evidence_id for row in source.sentences]
        if len(ids) != len(set(ids)):
            raise ValueError("evidence IDs must be unique within a source")
    if audit.model_run is False and audit.evidence_mode != EvidenceMode.REPLAY:
        raise ValueError("non-live audits must use replay evidence mode")
    return audit

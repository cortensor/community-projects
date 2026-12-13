"""Core Pydantic v2 domain schemas for DriftGuard."""

from __future__ import annotations

from enum import Enum
from pydantic import BaseModel, Field


class ClaimKind(str, Enum):
    """Supported documentation claim categories."""

    CLI_COMMAND = "cli_command"
    PYTHON_IMPORT = "python_import"
    REPO_PATH = "repo_path"


class VerdictStatus(str, Enum):
    """Deterministic or policy-waived outcome for a claim."""

    VERIFIED = "verified"
    DRIFT = "drift"
    INCONCLUSIVE = "inconclusive"
    WAIVED = "waived"


class Claim(BaseModel):
    """A single verifiable statement extracted from Markdown docs."""

    claim_id: str
    kind: ClaimKind
    source_file: str
    line_number: int = Field(ge=1)
    raw_text: str
    tokens: list[str] = Field(default_factory=list)


class EvidenceRecord(BaseModel):
    """Ground-truth check output produced by a read-only verifier."""

    claim_id: str
    status: VerdictStatus
    expected: str
    actual: str
    verifier_tool: str


class DriftFinding(BaseModel):
    """Confirmed drift discrepancy enriched with triage rationale."""

    claim: Claim
    evidence: EvidenceRecord
    severity: str = Field(pattern="^(high|medium|low)$")
    explanation: str
    suggested_fix: str = ""


class PatchProposal(BaseModel):
    """Unified diff proposal stored strictly outside target files."""

    target_file: str
    unified_diff: str
    rationale: str


class DriftAuditReport(BaseModel):
    """Top-level typed audit report returned by DriftCoordinator."""

    repo_name: str
    session_id: str
    provider_used: str
    total_claims_scanned: int = Field(ge=0)
    findings: list[DriftFinding] = Field(default_factory=list)
    patches: list[PatchProposal] = Field(default_factory=list)
    blocks_exercised: list[str] = Field(default_factory=list)
    sdk_observations: list[str] = Field(default_factory=list)

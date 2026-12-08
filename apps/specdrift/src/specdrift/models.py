"""Pydantic structured-output models for SpecDrift OpenMinion 0.1.25 runs."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


DriftKind = Literal[
    "PHANTOM_EXPORT",
    "UNDOCUMENTED_EXPORT",
    "CLI_FLAG_DRIFT",
    "VERSION_MISMATCH",
]
Severity = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]


class DriftFinding(BaseModel):
    kind: DriftKind
    severity: Severity
    symbol_or_flag: str
    source_location: str
    doc_location: str
    evidence: str
    suggested_fix: str


class PatchProposal(BaseModel):
    target_file: str
    find_text: str
    replace_text: str
    rationale: str


class DriftAuditReport(BaseModel):
    repo_name: str
    package_version: str
    verdict: Literal["CLEAN", "DRIFT_DETECTED"]
    drift_score: int = Field(ge=0, le=100, description="0=perfect sync, 100=severe drift")
    summary: str = ""
    findings: list[DriftFinding] = Field(default_factory=list)
    patch_proposals: list[PatchProposal] = Field(default_factory=list)
    checked_exports: list[str] = Field(default_factory=list)
    checked_cli_flags: list[str] = Field(default_factory=list)


class SubagentVerification(BaseModel):
    verified_count: int
    false_positives: list[str] = Field(default_factory=list)
    highest_risk_item: str
    verdict_note: str

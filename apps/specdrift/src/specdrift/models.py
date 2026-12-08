"""Pydantic structured-output models for SpecDrift OpenMinion 0.1.25 runs."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


DriftKind = Literal[
    "PHANTOM_EXPORT",
    "UNDOCUMENTED_EXPORT",
    "CLI_FLAG_DRIFT",
    "VERSION_MISMATCH",
    "SIGNATURE_DRIFT",
]
Severity = Literal["CRITICAL", "HIGH", "MEDIUM", "LOW"]


class DriftFinding(BaseModel):
    kind: DriftKind = Field(
        description="Drift category: PHANTOM_EXPORT, UNDOCUMENTED_EXPORT, CLI_FLAG_DRIFT, VERSION_MISMATCH, or SIGNATURE_DRIFT."
    )
    severity: Severity = Field(description="Severity level: CRITICAL, HIGH, MEDIUM, or LOW.")
    symbol_or_flag: str = Field(description="Exact symbol, function signature, CLI flag, or version string that drifted.")
    source_location: str = Field(description="Source file and line number from Python AST or pyproject.toml.")
    doc_location: str = Field(description="Markdown file path and line number where the drift appears.")
    evidence: str = Field(description="Concise factual explanation grounded in tool outputs.")
    suggested_fix: str = Field(description="Actionable remediation recommendation.")


class PatchProposal(BaseModel):
    target_file: str = Field(description="Relative path to the Markdown file to edit (e.g. 'README.md').")
    find_text: str = Field(description="Exact verbatim substring appearing once in target_file to replace.")
    replace_text: str = Field(description="Exact replacement text that resolves the drift in target_file.")
    rationale: str = Field(description="Short explanation of which finding this patch resolves.")


class DriftAuditReport(BaseModel):
    repo_name: str = Field(description="Package name from pyproject.toml.")
    package_version: str = Field(description="Package version from pyproject.toml.")
    verdict: Literal["CLEAN", "DRIFT_DETECTED"] = Field(description="CLEAN if findings is empty, else DRIFT_DETECTED.")
    drift_score: int = Field(ge=0, le=100, description="0=perfect sync, 100=severe drift.")
    summary: str = Field(default="", description="Concise 1-2 sentence executive summary of the audit.")
    findings: list[DriftFinding] = Field(default_factory=list, description="Exact list of verified drift findings.")
    patch_proposals: list[PatchProposal] = Field(
        default_factory=list,
        description="Concrete documentation patch proposals using target_file, find_text, replace_text, rationale.",
    )
    checked_exports: list[str] = Field(default_factory=list, description="All __all__ exports checked in Python AST.")
    checked_cli_flags: list[str] = Field(default_factory=list, description="All CLI flags checked in Python AST.")


class SubagentVerification(BaseModel):
    verified_count: int = Field(ge=0, description="Number of deterministic findings verified as genuine.")
    false_positives: list[str] = Field(default_factory=list, description="Any findings judged to be false positives.")
    highest_risk_item: str = Field(description="Highest-risk drifted symbol, flag, signature, or version (or 'none').")
    verdict_note: str = Field(description="One-sentence verification note.")

"""Typed Pydantic output contracts used across CorDoctor OpenMinion Agent turns."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field


SeverityLevel = Literal["critical", "high", "medium", "low", "info"]
HealthStatus = Literal["healthy", "degraded", "critical"]


class DiagnosticFinding(BaseModel):
    """One concrete misconfiguration, policy risk, or runtime error found."""

    code: str = Field(description="Short stable identifier, e.g. CORTENSOR_SESSION_MISSING")
    severity: SeverityLevel = Field(description="Impact severity level")
    component: str = Field(description="Affected subsystem, e.g. providers.cortensor or storage")
    evidence: str = Field(description="Sanitized factual evidence from config, env, or logs")
    remediation_code: str = Field(
        description=(
            "Machine-applicable fix key when auto-remediable "
            "(e.g. fix_cortensor_session, fix_cortensor_timeouts, scrub_plaintext_api_key, "
            "fix_portable_storage_path, restore_console_channel, ensure_gitignore_env, "
            "fix_gateway_timeout) or 'manual'"
        )
    )
    explanation: str = Field(description="Concise explanation of why this breaks runtime execution")


class SecurityAuditSummary(BaseModel):
    """Structured output returned by the bounded security_specialist subagent."""

    secret_hygiene_ok: bool = Field(description="True only when no plaintext secrets or unignored .env risks exist")
    policy_posture: str = Field(description="Assessment of action_policy, channels, and tool scopes")
    risk_items: list[str] = Field(default_factory=list, description="Specific security or policy warnings")


class DoctorReport(BaseModel):
    """Canonical structured diagnostic report produced by CorDoctor."""

    incident_title: str = Field(description="Short human-readable incident summary")
    overall_status: HealthStatus = Field(description="Workspace health posture")
    cortensor_readiness: str = Field(
        description="Readiness summary for Cortensor Router/Portal or configured LLM provider"
    )
    root_cause_summary: str = Field(description="2-3 sentence technical root cause synthesis")
    findings: list[DiagnosticFinding] = Field(default_factory=list)
    recommended_fix_codes: list[str] = Field(
        default_factory=list,
        description="Ordered list of machine-applicable remediation_code values to apply",
    )
    matched_runbook_id: str | None = Field(
        default=None,
        description="ID of a matching past incident from MemoryBundle if recurring, else null",
    )


class VerificationReport(BaseModel):
    """Post-remediation verification verdict in the same OpenMinion session."""

    resolved: bool = Field(description="True if all critical/high issues are now resolved")
    overall_status: HealthStatus = Field(description="Post-remediation health status")
    remaining_issues: list[str] = Field(default_factory=list)
    verification_summary: str = Field(description="Brief confirmation of verified state")

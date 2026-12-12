"""Runbook Sentinel: Git, CI failure triage, and runbook verification agent on OpenMinion 0.1."""

from .agent import RunbookSentinel, TriageExecutionOutcome
from .config_presets import build_agents_config, write_agents_config
from .evidence import AuditStore, EvidenceLedger, RequestRecord
from .models import (
    CIFailureFinding,
    ConfigReadinessFinding,
    GitCommitInfo,
    GitSummary,
    RemediationAction,
    RunbookCheckResult,
    TriageReport,
)

__version__ = "0.1.0"

__all__ = [
    "AuditStore",
    "CIFailureFinding",
    "ConfigReadinessFinding",
    "EvidenceLedger",
    "GitCommitInfo",
    "GitSummary",
    "RemediationAction",
    "RequestRecord",
    "RunbookCheckResult",
    "RunbookSentinel",
    "TriageExecutionOutcome",
    "TriageReport",
    "__version__",
    "build_agents_config",
    "write_agents_config",
]

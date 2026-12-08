"""SpecDrift — Autonomous API-Contract & Documentation Drift Auditor on OpenMinion 0.1.25."""

from .analyzer import (
    apply_confined_patch,
    compute_drift,
    scan_markdown_docs,
    scan_python_ast,
    scan_repository,
)
from .memory_store import diff_drift_baselines, export_drift_baseline, load_drift_baseline
from .models import DriftAuditReport, DriftFinding, PatchProposal, SubagentVerification

__all__ = [
    "DriftAuditReport",
    "DriftFinding",
    "PatchProposal",
    "SubagentVerification",
    "apply_confined_patch",
    "compute_drift",
    "diff_drift_baselines",
    "export_drift_baseline",
    "load_drift_baseline",
    "scan_markdown_docs",
    "scan_python_ast",
    "scan_repository",
]
__version__ = "0.1.0"

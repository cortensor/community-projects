"""Cortensor Proof-of-Inference (PoI) Guard built on OpenMinion 0.1 SDK."""

from .config import PoiGuardConfig
from .consensus import evaluate_consensus
from .schemas import (
    ApprovalAuditEvent,
    ConsensusReport,
    ForensicFinding,
    NodeInferenceSample,
    PairwiseSimilarity,
    ReleaseGuardVerdict,
    ScenarioDefinition,
    VerificationRunRecord,
)

__version__ = "0.1.0"

__all__ = [
    "ApprovalAuditEvent",
    "ConsensusReport",
    "ForensicFinding",
    "NodeInferenceSample",
    "PairwiseSimilarity",
    "PoiGuardConfig",
    "ReleaseGuardVerdict",
    "ScenarioDefinition",
    "VerificationRunRecord",
    "__version__",
    "evaluate_consensus",
]

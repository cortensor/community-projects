"""Cortensor OpenMinion Verifier — Multi-Node Proof-of-Inference (PoI) Agent Suite."""

from __future__ import annotations

__version__ = "0.1.0"
OPENMINION_TARGET_VERSION = "0.1.25"

from .cortensor_client import CortensorClient, CortensorConfig, NodeInferenceResult
from .scoring import ConsensusReport, NodeRubricScore, evaluate_poi_consensus
from .sdk_bridge import (
    Agent,
    AgentOutputValidationError,
    AgentRunResult,
    APIRuntime,
    Handoff,
    ProviderError,
    RuntimeTurnHandle,
    SubagentRunContext,
    TurnChunk,
    TurnError,
    TurnResponse,
    TurnTimeoutError,
    native_openminion_available,
    subagent,
    tool,
)
from .workflow import BENCHMARK_SCENARIOS, VerificationWorkflow, run_verification

__all__ = [
    "APIRuntime",
    "Agent",
    "AgentOutputValidationError",
    "AgentRunResult",
    "BENCHMARK_SCENARIOS",
    "ConsensusReport",
    "CortensorClient",
    "CortensorConfig",
    "Handoff",
    "NodeInferenceResult",
    "NodeRubricScore",
    "OPENMINION_TARGET_VERSION",
    "ProviderError",
    "RuntimeTurnHandle",
    "SubagentRunContext",
    "TurnChunk",
    "TurnError",
    "TurnResponse",
    "TurnTimeoutError",
    "VerificationWorkflow",
    "__version__",
    "evaluate_poi_consensus",
    "native_openminion_available",
    "run_verification",
    "subagent",
    "tool",
]

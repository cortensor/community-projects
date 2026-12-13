"""PreMortemMinion: Adversarial chaos-engineering swarm on OpenMinion 0.1."""

from premortem_minion.models import (
    AttackResult,
    AttackScenario,
    ChaosAttackPlan,
    CrashEvidence,
    PatchProposal,
    PreMortemRunSummary,
    TelemetryEvent,
    VerificationSummary,
)
from premortem_minion.swarm import PreMortemOrchestrator

__version__ = "0.1.0"

__all__ = [
    "AttackResult",
    "AttackScenario",
    "ChaosAttackPlan",
    "CrashEvidence",
    "PatchProposal",
    "PreMortemOrchestrator",
    "PreMortemRunSummary",
    "TelemetryEvent",
    "VerificationSummary",
    "__version__",
]


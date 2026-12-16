"""EvidenceDesk — claim-verification agent built on the OpenMinion SDK."""

from .models import EvidenceVerdict, Quote, ReviewerOpinion
from .workflow import VerificationResult, verify_claim

__all__ = [
    "EvidenceVerdict",
    "Quote",
    "ReviewerOpinion",
    "VerificationResult",
    "verify_claim",
]
__version__ = "0.1.0"

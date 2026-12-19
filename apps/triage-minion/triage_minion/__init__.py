"""TriageMinion - an OpenMinion 0.1 agent for office-operations request triage."""
from .pipeline import TriageMinion
from .store import Store

__all__ = ["TriageMinion", "Store"]
__version__ = "0.1.0"

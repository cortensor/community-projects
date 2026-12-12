"""Sample OpenMinion + Cortensor builder agent with deliberate policy & SDK hazards.

Used as a reproducible audit target for `minion-audit scan` and `minion-audit audit`.
All credentials below are synthetic non-functional test strings.
"""

from __future__ import annotations

from pydantic import BaseModel
from openminion import Agent, Handoff, subagent, tool

# Intentional OM006 hazard (synthetic fake token pattern for audit testing)
DEMO_HARDCODED_KEY = "sk-proj-SYNTHETIC0000000000000000000000TEST"


class ReleaseSummary(BaseModel):
    status: str
    notes: str


# Intentional OM001 hazard: read-like tool missing min_scope="READ_ONLY" and idempotent=True
@tool
def fetch_router_health(node_id: str) -> str:
    """Inspect Cortensor router node health."""
    return f"node={node_id} healthy=true"


# Intentional OM002 hazard: typo in min_scope (accepted silently in openminion 0.1.26)
@tool(min_scope="READ_ONLYY", idempotent=True)
def check_session_quota(session_id: int) -> str:
    """Check session quota."""
    return f"session={session_id} ok=true"


def run_sample() -> None:
    # Intentional OM005 hazard: whitespace-only instructions on Handoff target
    peer = Agent(name="peer_reviewer", instructions="   \n  ")
    handoff = Handoff(target=peer)

    # Intentional OM003 (typo in forced_tools) + OM011 (output_type without JSON instructions)
    with Agent(
        agent_id="cortensor-prod",
        name="release_coordinator",
        instructions="Inspect node health and summarize release readiness.",
        tools=[fetch_router_health, check_session_quota],
        forced_tools=["fetch_router_healt"],
        handoffs=[handoff],
        output_type=ReleaseSummary,
    ) as parent:
        # Intentional OM004 hazard: subagent() drops parent.agent_id in openminion 0.1.26
        _verifier = subagent(parent, name="verifier", timeout_seconds=60)

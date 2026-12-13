"""Peer OpenMinion Handoff target for policy-gated unified diff drafting."""

from __future__ import annotations

from openminion import Agent, Handoff

from driftguard.tools.patch_export_tool import write_patch_bundle


def create_patch_drafter_agent(
    *,
    config_path: str | None = None,
    agent_id: str | None = "patch_drafter",
    model: str | None = None,
) -> Agent:
    """Create the peer PatchDrafter Agent holding the gated write_patch_bundle tool."""
    return Agent(
        name="patch-drafter",
        config_path=config_path,
        agent_id=agent_id,
        model=model,
        instructions=(
            "Draft minimal unified diff patches for confirmed documentation drift "
            "and export proposals strictly via write_patch_bundle."
        ),
        tools=[write_patch_bundle],
    )


def create_patch_handoff(drafter: Agent) -> Handoff:
    """Wrap PatchDrafter in an OpenMinion Handoff record."""
    return Handoff(
        target=drafter,
        name="transfer_to_patch_drafter",
        description="Hand off confirmed DRIFT findings to draft unified .diff patch bundles.",
    )

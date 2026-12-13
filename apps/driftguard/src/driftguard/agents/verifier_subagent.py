"""Bounded OpenMinion subagent for read-only ground-truth claim verification."""

from __future__ import annotations

from openminion import Agent, subagent

from driftguard.tools.cli_verify_tool import verify_cli_command
from driftguard.tools.import_verify_tool import verify_python_symbol
from driftguard.tools.path_verify_tool import verify_repo_path


def create_verifier_subagent(parent: Agent, timeout_seconds: int = 120) -> Agent:
    """Spawn a bounded read-only subagent carrying deterministic verifier tools."""
    return subagent(
        parent,
        name="evidence-verifier",
        instructions=(
            "Verify documentation claims using only the provided READ_ONLY tools. "
            "Report verified vs drifted observations faithfully with exact expected and actual values."
        ),
        tools=[verify_cli_command, verify_python_symbol, verify_repo_path],
        timeout_seconds=timeout_seconds,
    )

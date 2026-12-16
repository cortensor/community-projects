#!/usr/bin/env python3
"""Subagent inheriting parent tools can return UNEXECUTABLE_TOOL_ENVELOPE.

Needs a real model. The fix used in EvidenceDesk: pass tools=[] explicitly
and a typed output_type to the reviewer subagent.
"""
from _common import print_ids, real_config
from openminion import Agent, subagent, tool


@tool(min_scope="WRITE_SAFE", idempotent=False)
def write_packet(path: str, content: str) -> str:
    """Write a packet file to disk."""
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content)
    return f"wrote {path}"


with Agent(
    instructions="You save submission packets using write_packet.",
    tools=[write_packet],
    session_id="repro-subagent-parent",
    config_path=real_config(),
) as agent:
    child = subagent(
        agent,
        instructions="You are an independent reviewer. Answer in one sentence.",
        name="reviewer",
        # NOTE: no tools= argument -> inherits the parent's tools
    )
    result = child.run(
        "Review this verdict: supported, quote matches. Agree or disagree?",
        timeout_seconds=240,
    )

print("subagent reply:", result.text[:400])
print("stats:", result.stats)
print_ids(result)
print("OBSERVED on 0.1.25: '[system: UNEXECUTABLE_TOOL_ENVELOPE] The model")
print("generated a tool envelope that could not be executed...'")

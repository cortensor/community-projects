#!/usr/bin/env python3
"""forced_tools + WRITE_SAFE tool: approval callback intermittently
never invoked (original run); two 12 Dec 2026 re-runs behaved correctly.

Needs a real model (env vars, see repros/README.md). Compare with the same
script minus forced_tools: approval deny/allow both work.
"""
import os

from _common import print_ids, real_config
from openminion import Agent, tool

writes, approvals = [], []


@tool(min_scope="WRITE_SAFE", idempotent=False)
def write_packet(path: str, content: str) -> str:
    """Write a packet file to disk."""
    writes.append(path)
    with open(path, "w", encoding="utf-8") as handle:
        handle.write(content)
    return f"wrote {path}"


def deny(tool_name, args, approval_id):
    approvals.append((tool_name, args, approval_id))
    return False


target = "/tmp/evidencedesk-repro-packet.txt"
if os.path.exists(target):
    os.remove(target)

with Agent(
    instructions="Use write_packet to save the packet exactly as asked.",
    tools=[write_packet],
    forced_tools=["write_packet"],
    session_id="repro-forced-write",
    config_path=real_config(),
) as agent:
    result = agent.run(
        f"Write packet to {target} with content hello",
        timeout_seconds=240,
        approval_callback=deny,
    )

print("reply:", result.text[:300])
print("approvals seen:", approvals)
print("writes:", writes, "file exists:", os.path.exists(target))
print("stats:", result.stats)
print_ids(result)
print("ORIGINAL OBSERVED on 0.1.25: approvals == [], tool never ran, reply")
print("'I could not safely update the task conditions. Please restate...'")
print("Two 12 Dec 2026 re-runs: callback invoked, denial respected.")

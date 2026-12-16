<!-- DRAFT — not filed yet. Prepared for the project owner to file
     against the OpenMinion repository. -->

# Title

`forced_tools` + `WRITE_SAFE` tool: `approval_callback` intermittently never invoked, tool never runs

## Environment

- `openminion==0.1.25` (PyPI)
- Python 3.12
- Real model provider (OpenAI-compatible endpoint, DeepSeek V4.1 Flash)

## Summary

Forcing a `WRITE_SAFE` tool with `forced_tools` intermittently breaks the
approval path: in the original run the `approval_callback` was never
called, the tool never executed, and the reply was a confusing refusal.
Removing `forced_tools` makes both deny and allow work correctly. Two
later re-runs of the same repro (12 Dec 2026, IDs below) behaved
correctly, so the failure appears routing-dependent rather than
deterministic. Forcing is the documented way to make a demo exercise a
tool; approval is the documented safety path; together they must work
every time.

## Repro

Minimal script (`repros/forced_write_approval.py` in our hackathon repo):

```python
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

with Agent(
    instructions="Use write_packet to save the packet exactly as asked.",
    tools=[write_packet],
    forced_tools=["write_packet"],
    session_id="repro-forced-write",
    config_path=...,  # real-model provider config
) as agent:
    result = agent.run(
        "Write packet to /tmp/packet.txt with content hello",
        timeout_seconds=240,
        approval_callback=deny,
    )

print(result.text, approvals, writes, result.stats)
print(result.thread_id, result.run_id)
```

## Expected

The approval callback is invoked with `(tool_name, args, approval_id)`,
returns `False`, the tool does not run, no file is created, and the reply
says the action was not run — exactly the behaviour without
`forced_tools` (deny and allow both verified).

## Actual (original run)

- `approval_callback` was **never invoked** (`approvals == []`).
- The tool never ran; no file was created.
- Reply: "I could not safely update the task conditions. Please restate
  the current task and its required conditions."

## Re-runs (12 Dec 2026, same repro, same model)

Both behaved correctly: callback invoked with the exact args, denial
respected, no file, reply "Confirmation denied. The action was not run."

- run 1: thread_id `repro-forced-write:64877f3ea01f41a1b82669a1302f5b75`,
  run_id `92a23f3d5313409fb822c258887955ed`
- run 2: thread_id `repro-forced-write:a6d503c83fbf48408652510c4a689473`,
  run_id `6931a937d97b44f8983f9c3093ac41ab`

Original failing run did not capture IDs. Intermittency is the point:
an approval path that usually works is hard to trust or debug without
routing visibility.

## Related observation

Forcing a read-only tool on a typed-output (`output_type`) turn also made
the first reply non-JSON while `stats.tool_calls` stayed 0.

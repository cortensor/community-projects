<!-- DRAFT — not filed yet. Prepared for the project owner to file
     against the OpenMinion repository. -->

# Title

Subagent inheriting parent tools can return `[system: UNEXECUTABLE_TOOL_ENVELOPE]`; tool inheritance should be opt-in

## Environment

- `openminion==0.1.25` (PyPI)
- Python 3.12
- Real model provider (OpenAI-compatible endpoint, DeepSeek V4.1 Flash)

## Summary

`subagent(parent, ...)` without an explicit `tools=` inherits the
parent's tools. In our reviewer-subagent setup that produced a blocked
reply the caller cannot recover from. Passing `tools=[]` explicitly
fixed it. Beyond the error, inheriting **write** tools into a child by
default is a footgun: a bounded reviewer should not silently gain the
parent's write surface.

## Repro

Minimal script (`repros/subagent_tool_envelope.py` in our hackathon
repo): parent agent with a `WRITE_SAFE` `write_packet` tool registered,
then `subagent(parent, instructions="You are an independent reviewer...",
name="reviewer")` *without* `tools=`, run a one-sentence review prompt.

## Expected

Either the child runs with no tools by default (opt-in inheritance), or
inherited tools execute normally in the child.

## Actual

Reply: `[system: UNEXECUTABLE_TOOL_ENVELOPE] The model generated a tool
envelope that could not be executed.` — a blocked envelope with nothing
actionable for the caller. `tools=[]` explicitly makes the same setup
work.

## IDs

<!-- Original run did not capture thread/run IDs; the repro now prints
     result.thread_id / result.run_id on re-run. -->

- thread_id: _not captured in original run_
- run_id: _not captured in original run_

## Suggestion

Default subagent tools to none, document inheritance explicitly, and
surface envelope failures as a typed exception instead of a system-text
reply.

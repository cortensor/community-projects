<!-- DRAFT — not filed yet. Prepared for the project owner to file
     against the OpenMinion repository. -->

# Title

Echo provider: `forced_tools` silently no-ops; `output_type` raises schema validation error instead of a clear signal

## Environment

- `openminion==0.1.25` (PyPI)
- Python 3.12
- Echo provider (credential-free), no API key needed to reproduce

## Summary

Echo is every new builder's first run, and its failure modes teach the
wrong lessons:

1. `forced_tools` on echo silently does nothing — the forced tool is
   never called and there is no warning.
2. `output_type=<Pydantic model>` on echo raises
   `AgentOutputValidationError` on the echoed text, instead of a clear
   "echo cannot produce structured output" signal.

## Repro 1 — forced tool never called

```python
from openminion import Agent, tool

calls = []

@tool(min_scope="READ_ONLY", idempotent=True)
def lookup_order(order_id: str) -> str:
    """Return the current status for one order."""
    calls.append(order_id)
    return f"order {order_id}: ready"

with Agent(
    instructions="Use lookup_order and answer in one sentence.",
    tools=[lookup_order],
    forced_tools=["lookup_order"],
    session_id="repro-echo-forced",
    config_path=...,  # echo provider config
) as agent:
    result = agent.run("Check order A-104", timeout_seconds=60)

print(result.text, calls, result.stats)
```

Expected: the forced tool runs (that is what "forced" promises), or echo
warns that it cannot honour `forced_tools`.

Actual: tool never called, `calls == []`, `stats.tool_calls == 0`, reply
echoes the input (`"default: Check order A-104"`), no warning.

IDs from a re-run on 12 Dec 2026:

- thread_id: `repro-echo-forced:48af5e2c68f64931812e38ea2d83f2c0`
- run_id: `0716793986b249a497e69ec9d073a1a0`

## Repro 2 — typed output on echo

Same setup with `output_type=<any Pydantic model>` and a prompt asking
for that JSON.

Expected: a clear error/placeholder signalling echo cannot produce
structured output (or schema-shaped placeholder JSON).

Actual: `AgentOutputValidationError` raised on the echoed text. The
exception carries only `raw_text` and `validation_error` — no
thread/run IDs, no result object.

## Suggestion

Make echo honest: either simulate the forced tool call, warn loudly, or
raise a dedicated "echo cannot do X" error for `forced_tools` and
`output_type`.

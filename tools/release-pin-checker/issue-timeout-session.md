**Environment**
- openminion 0.1.23 (pip), Python 3.13, Windows 11
- Provider: `openai` adapter pointed at LM Studio (`base_url: http://localhost:1234/v1`, model `qwen/qwen3-4b`, `tool_call_strategy: native`). Any provider that makes tool calls should do.
- `runtime.chat_turn_timeout_seconds: 20` to make the timeout quick (the default 90 s hits the same path with a slower tool).

**Steps to reproduce**
```python
import json, time
from openminion import Agent, ProviderError, tool

@tool(min_scope="READ_ONLY", idempotent=True)
def slow_lookup(item: str) -> str:
    """Look up an item. Takes 40 seconds."""
    time.sleep(40)
    return json.dumps({"item": item, "status": "ok"})

for attempt in (1, 2, 3):
    try:
        with Agent(instructions="Call slow_lookup once, then answer in one line.",
                   tools=[slow_lookup], session_id="repro-1", config_path="agents.json") as agent:
            print(attempt, agent.run("Look up item A-1").text)
    except Exception as exc:
        print(attempt, type(exc).__name__, exc)
```

**Actual**
```
1 TurnTimeoutError: Turn execution timed out after 20.00 seconds.
2 ProviderError: INVALID_ARGUMENT: The configured model provider failed before it could return a decision (Tool transcript invariant failed). Please retry or switch models.
3 ProviderError: INVALID_ARGUMENT: ... (Tool transcript invariant failed) ...
```
Every later run in that session fails the same way, including a plain `agent.run("hello")` with no tools. A new `session_id` works.

What the store shows for the session (`events` table): run 1 has `run.running` and nothing after it, no `run.failed` and no tool result. Runs 2 to 4 each end in `run.failed` with the transcript error. So the call that was in flight when the turn timed out is replayed into every later request without a result, and `validate_tool_transcript` rejects it (`incomplete_result_batch` would be my guess; the reason code is not visible, see below).

**Expected**
- After a timeout the session stays usable: the next run either drops the unfinished tool call or replays it with a synthetic result such as `{"status": "cancelled", "reason": "turn timeout"}`.
- Run 1 gets a terminal event (`run.failed` / timed out), like runs 2 to 4.

**Two smaller things on the same path**
1. The message blames the provider ("The configured model provider failed before it could return a decision") although nothing reached the provider: the request failed local transcript validation in `modules/llm/runtime/client.py` (`_validate_request_transcript`). Something like "This session's tool transcript is incomplete (a previous turn was interrupted)" would point people at the session, not at the model.
2. `ProviderError.details` is `{'reason_code': 'provider_invalid_request'}`, so the `ToolTranscriptError.reason_code` from `validate_tool_transcript` is lost. Passing it through would make this quick to diagnose.

**Suggested fix**
In the timeout handler around `execute_gateway_turn_impl` (`services/runtime/ingress/execution.py`, where `asyncio.TimeoutError` becomes `TurnTimeoutError`), record the run as failed and append a cancelled result for each tool call of that run that has no result, before raising. A `openminion session repair <id>` command would also let people rescue sessions that are already stuck.

Found while building an OpenMinion agent for Cortensor Hackathon #5: my first runs used a network tool that took about two minutes, so the default 90 s turn limit cut it, and the session could not be used again.

Prepared with AI assistance (Claude Code); the repro and outputs above were run on my machine.

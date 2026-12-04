# First turn of a fresh session returns "I could not safely update the task conditions" on Gemini

OpenMinion 0.1.25, Windows 11, Python 3.14.3, `gemini` provider preset, model `gemini-3.5-flash-lite` (also seen with `gemini-2.5-flash`).

## Steps

1. `openminion setup --provider gemini --model gemini-3.5-flash-lite --no-chat`
2. Run this:

```python
from openminion import Agent

with Agent(session_id="fresh-1") as agent:
    print(agent.run("Remember that the launch color is teal.").text)
```

## Expected

The model's answer, as in `examples/sdk/sessions.py`.

## Actual

```
openminion: I could not safely update the task conditions. Please restate the current task and its required conditions.
```

The run completes without an exception. Wrapping `resolve_entry_task_update` shows the reason, which the log does not:

```
REJECTED: A new task requires an objective
model sent: [{"tool": "respond", "task_update": {"set_conditions": [{"quote": "Remember that the launch color is teal.", "key": "launch_color"}], "expected_revision": 0, "user_quote": "Remember that the launch color is teal.", "operation": "start"}}]
active task before: None
```

`TaskContextUpdate.objective` is optional in the schema (`default=None`), but `updated_task_context` raises for `start` without it. The log event `brain.task_context.rejected` only says `invalid_or_missing_update`.

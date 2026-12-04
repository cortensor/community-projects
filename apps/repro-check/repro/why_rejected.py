"""Print the reason behind "I could not safely update the task conditions".

The runtime catches a ValueError in the task-entry step and replaces the
model's answer with a canned clarify message. The log event carries only
`invalid_or_missing_update`. This script wraps the resolver to print the
actual exception text and the `task_update` the model sent.

Usage: python repro/why_rejected.py ["message"]
"""

from __future__ import annotations

import json
import logging
import sys
import uuid

from openminion import Agent
from openminion.modules.brain.loop.context import task_entry

_original = task_entry.resolve_entry_task_update


def _traced(state, response, **kwargs):
    calls = list(response.tool_calls or [])
    sent = [
        {"tool": call.name, "task_update": call.arguments.get("task_update")}
        for call in calls
    ]
    try:
        return _original(state, response, **kwargs)
    except ValueError as exc:
        print("REJECTED:", exc)
        print("user_input:", repr(kwargs.get("user_input")))
        print("model sent:", json.dumps(sent, ensure_ascii=False, default=str))
        print("active task before:", state.resolved_task_context)
        raise


task_entry.resolve_entry_task_update = _traced


def main() -> int:
    logging.disable(logging.INFO)
    message = sys.argv[1] if len(sys.argv) > 1 else "Remember that the launch color is teal."
    with Agent(session_id="why-" + uuid.uuid4().hex[:10]) as agent:
        result = agent.run(message)
    print("text:", repr(result.text))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

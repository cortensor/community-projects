"""Minimal repro: a turn that times out while a tool is running leaves the session unusable.

Setup: an OpenAI-compatible provider that supports tool calls (here LM Studio, qwen/qwen3-4b) and
runtime.chat_turn_timeout_seconds = 20 in the config passed below.

Expected: run 2 in the same session either works or reports the earlier timeout.
Actual (openminion 0.1.23): run 2 raises ProviderError INVALID_ARGUMENT "Tool transcript invariant failed",
and every later run in that session does too. A new session_id works.
"""
import json
import sys
import time
from pathlib import Path

from openminion import Agent, ProviderError, tool

CONFIG = Path(sys.argv[1]).resolve()
SESSION = sys.argv[2] if len(sys.argv) > 2 else f"repro-{int(time.time())}"


@tool(min_scope="READ_ONLY", idempotent=True)
def slow_lookup(item: str) -> str:
    """Look up an item. Takes 40 seconds."""
    time.sleep(40)
    return json.dumps({"item": item, "status": "ok"})


for attempt in (1, 2, 3):
    try:
        with Agent(instructions="/no_think\nCall slow_lookup once with the item the user names, then answer in one line.",
                   tools=[slow_lookup], session_id=SESSION, config_path=str(CONFIG)) as agent:
            print(attempt, "OK:", agent.run("Look up item A-1").text[:120])
    except ProviderError as exc:
        print(attempt, "ProviderError:", exc)
    except Exception as exc:  # TurnTimeoutError on the first attempt
        print(attempt, type(exc).__name__ + ":", str(exc)[:160])
print("session:", SESSION)

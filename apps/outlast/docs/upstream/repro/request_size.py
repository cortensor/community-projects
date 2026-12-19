"""What OpenMinion sends to the model for one turn of an agent that has one line of
instructions and no tools of its own. Offline: the provider is a stub on 127.0.0.1.

    uv run python docs/upstream/repro/request_size.py

It builds an OpenMinion home with `openminion setup` for each of two presets, runs one
turn, and prints the size of every request the stub received and what it was made of.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))

from examples.long_brief.profiles import PROFILES, build_home  # noqa: E402
from outlast.testing.stub_model import StubModel  # noqa: E402

INSTRUCTIONS = "You answer in one word."
MESSAGE = "Say ok."


def one_turn(profile_name: str) -> list[dict]:
    with StubModel() as stub, tempfile.TemporaryDirectory() as folder:
        env = build_home(PROFILES[profile_name], Path(folder) / "home", base_url=stub.url, lean=False)
        os.environ.update(env)
        from openminion import Agent

        with Agent(instructions=INSTRUCTIONS, session_id=f"size-{profile_name}") as agent:
            agent.run(MESSAGE, timeout_seconds=120)
        return list(stub.requests)


def describe(body: dict) -> str:
    tools = body.get("tools") or []
    messages = body.get("messages") or []
    system = sum(len(m["content"]) for m in messages if m.get("role") == "system" and isinstance(m.get("content"), str))
    user = sum(len(m["content"]) for m in messages if m.get("role") == "user" and isinstance(m.get("content"), str))
    choice = body.get("tool_choice")
    forced = choice["function"]["name"] if isinstance(choice, dict) else None
    names = ", ".join(tool["function"]["name"] for tool in tools)
    return (f"{len(json.dumps(body)):>6} bytes: system text {system:>6} chars, user text {user:>4} chars, "
            f"{len(tools)} tool definitions {len(json.dumps(tools)):>6} bytes ({names})"
            + (f", forced to call {forced}" if forced else ""))


def main() -> None:
    print(f"openminion {version('openminion')}; agent instructions: {len(INSTRUCTIONS)} chars; message: {len(MESSAGE)} chars")
    for name, preset in (("stub", "custom-openai-compatible"), ("stub-portal", "cortensor-portal")):
        requests = one_turn(name)
        print(f"\npreset {preset}: {len(requests)} requests for one turn")
        for body in requests:
            print("  " + describe(body))


if __name__ == "__main__":
    main()

"""Grounded tool-use test — the smallest MinionMesh run that proves the
Researcher's tools really execute against a real (local) model.

A plain ``openminion.Agent`` (profile ``researcher``, native tool-call
strategy) is told to call ``list_sources``, then ``read_source`` for
``01_origins.md``, then quote the document's first fact.

Recorded result (2026-12-03, qwen2.5:1.5b via local Ollama, 758 s):
the agent quoted the first fact of 01_origins.md verbatim —

    "In 1817, Karl Drais demonstrated a wooden two-wheeled machine in
    Mannheim, Germany. Riders pushed themselves along with their feet.
    It had no pedals and is usually called the draisine or
    "running machine"."

Tool execution is independently verifiable in OpenMinion's state store:
the session ``minionmesh-tooltest`` contains a ``run.waiting_tool`` event
(run started 02:25:17 UTC, tool phase completed 02:37:51 UTC).

Run:  python examples/grounded_tool_test.py
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

from openminion import Agent

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from minionmesh.desk import CONFIG_PATH  # noqa: E402
from minionmesh.tools import list_sources, read_source  # noqa: E402


def main() -> None:
    agent = Agent(
        instructions=(
            "You must use your tools. First call list_sources, then call "
            "read_source for 01_origins.md, then quote the first fact from "
            "it in one sentence."
        ),
        config_path=str(CONFIG_PATH),
        agent_id="researcher",
        tools=[list_sources, read_source],
        name="tooltest",
        session_id="minionmesh-tooltest",
    )
    t0 = time.time()
    result = agent.run(
        "Use your tools now: list the sources, read 01_origins.md, and "
        "quote its first fact."
    )
    print(f"OK {time.time() - t0:.0f}s")
    print(result.text)


if __name__ == "__main__":
    main()

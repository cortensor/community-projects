"""Building-block probes for MinionMesh — run separately from the main demo.

Exercises, against the same local Ollama-backed config:
  1. Streaming: ``Agent.run_stream`` event flow for a one-line question.
  2. Provider error handling: an Agent pointed at a non-existent model.
  3. Tool error handling: ``read_source`` called with a missing file name,
     both directly and through an agent run.

Run:  python examples/probes.py  (writes examples/probes_output.txt)
"""

from __future__ import annotations

import time
import traceback
from pathlib import Path

from openminion import Agent

import sys

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from minionmesh.desk import CONFIG_PATH  # noqa: E402
from minionmesh.tools import list_sources, read_source  # noqa: E402

OUT = Path(__file__).resolve().parent / "probes_output.txt"
lines: list[str] = []


def log(text: str = "") -> None:
    print(text, flush=True)
    lines.append(text)


def probe_streaming() -> None:
    log("===== PROBE 1: run_stream =====")
    agent = Agent(
        instructions="Answer in one short sentence.",
        config_path=str(CONFIG_PATH),
        agent_id="coordinator",
        name="streamer",
        session_id="minionmesh-probe-stream",
    )
    t0 = time.time()
    event_types: list[str] = []
    final_text = ""
    try:
        for event in agent.run_stream("What is a draisine? One sentence."):
            event_types.append(type(event).__name__)
            text = getattr(event, "text", None) or getattr(event, "delta", None)
            if isinstance(text, str):
                final_text += text
        log(f"events seen: {event_types}")
        log(f"assembled text: {final_text!r}")
    except Exception:
        log("run_stream raised:")
        log(traceback.format_exc())
    log(f"elapsed: {time.time()-t0:.0f}s")


def probe_bad_model() -> None:
    log("\n===== PROBE 2: non-existent model (error handling) =====")
    agent = Agent(
        instructions="Answer briefly.",
        config_path=str(CONFIG_PATH),
        agent_id="coordinator",
        model="qwen2.5:99b-does-not-exist",
        name="bad-model",
        session_id="minionmesh-probe-badmodel",
    )
    try:
        result = agent.run("Say hello.")
        log(f"NO ERROR — unexpected result: {result.text!r}")
    except Exception as exc:  # noqa: BLE001 - probe records whatever surfaces
        log(f"exception type: {type(exc).__module__}.{type(exc).__name__}")
        log(f"exception message: {exc}")


def probe_tool_error() -> None:
    log("\n===== PROBE 3: tool error (missing source file) =====")
    try:
        read_source("99_missing.md")
        log("direct call: NO ERROR — unexpected")
    except Exception as exc:  # noqa: BLE001
        log(f"direct call raised {type(exc).__name__}: {exc}")
    agent = Agent(
        instructions=(
            "You must call read_source with the exact file name the user "
            "gives, then report what happened in one sentence."
        ),
        config_path=str(CONFIG_PATH),
        agent_id="researcher",
        tools=[list_sources, read_source],
        name="tool-error",
        session_id="minionmesh-probe-toolerror",
    )
    try:
        result = agent.run("Call read_source for '99_missing.md' and tell me what happened.")
        log(f"agent result: {result.text!r}")
    except Exception as exc:  # noqa: BLE001
        log(f"agent run raised {type(exc).__module__}.{type(exc).__name__}: {exc}")


if __name__ == "__main__":
    probe_streaming()
    probe_bad_model()
    probe_tool_error()
    OUT.write_text("\n".join(lines) + "\n", encoding="utf-8")
    log(f"\nWrote {OUT}")

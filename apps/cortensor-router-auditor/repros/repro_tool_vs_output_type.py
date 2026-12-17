#!/usr/bin/env python3
"""Minimal repro #2: Separating @tool execution from Pydantic output_type turns.

In OpenMinion 0.1, combining tool calls + structured output_type in a single
turn can cause certain OpenAI-compatible or router models to emit prose around
JSON or skip tool invocation. Splitting into (1) READ_ONLY tool gather turn and
(2) output_type synthesis turn in the same session keeps both reliable.
"""

from __future__ import annotations

import tempfile
from pathlib import Path
from pydantic import BaseModel

from openminion import APIRuntime, Agent, tool
from openminion.base.config import OpenMinionConfig


class SampleVerdict(BaseModel):
    status: str
    score: int


def main() -> None:
    @tool(min_scope="READ_ONLY", idempotent=True)
    def get_metric() -> str:
        """Return a sample deterministic metric."""
        return '{"latency_ms": 120, "ok": true}'

    cfg = OpenMinionConfig.from_dict({"agents": {"default": {"provider": "echo"}}})
    with tempfile.TemporaryDirectory() as tmp:
        rt = APIRuntime.from_config(config=cfg, home_root=Path(tmp), data_root=Path(tmp))
        try:
            with Agent(runtime=rt, tools=[get_metric], session_id="repro-split") as gatherer:
                r1 = gatherer.run("Call get_metric and summarize.")
                print("Gatherer run_state:", r1.run_state)
            with Agent(runtime=rt, session_id="repro-split") as synth:
                r2 = synth.run("Synthesize verdict for latency=120ms.")
                print("Synth run_state:", r2.run_state)
        finally:
            rt.close()


if __name__ == "__main__":
    main()

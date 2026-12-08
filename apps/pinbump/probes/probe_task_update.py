"""Live probe: why does the runtime reject the model's first tool-calling response?

Wraps OpenMinion's entry validator to print the ValueError and the task_update
patches the model sent. Run: uv run python probes/probe_task_update.py
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel

import openminion.modules.brain.loop.context.task_entry as task_entry
from openminion import Agent, AgentOutputValidationError, tool
from pinbump.cli import _load_dotenv

_load_dotenv()

orig = task_entry.resolve_entry_task_update
seen: list[dict] = []


def spy(state, response, **kw):
    calls = [{"name": c.name, "task_update": c.arguments.get("task_update"), "args": sorted(c.arguments)} for c in response.tool_calls or []]
    try:
        return orig(state, response, **kw)
    except ValueError as exc:
        seen.append({"error": str(exc), "calls": calls})
        raise


task_entry.resolve_entry_task_update = spy


@tool(min_scope="READ_ONLY", idempotent=True)
def lookup(term: str) -> str:
    """Look up one term."""
    return f"{term}: used on line 12"


class Out(BaseModel):
    answer: str


cfg = str(Path(".om/.openminion/agents.json").resolve())
for i, (tools, otype) in enumerate([([lookup], Out), ([lookup], None), ([], Out)]):
    seen.clear()
    label = f"tools={'yes' if tools else 'no'} output_type={'yes' if otype else 'no'}"
    with Agent(config_path=cfg, tools=tools, output_type=otype, instructions="Use lookup if useful. Return JSON {\"answer\": str}.") as a:
        try:
            r = a.run("Where is the term 'Agent' used? Answer briefly.", session_id=f"probe-tu-{i}")
            print(label, "-> ok:", repr(r.text[:120]))
        except AgentOutputValidationError as exc:
            print(label, "-> AgentOutputValidationError:", repr(str(exc.raw_text)[:120]))
    for s in seen:
        print("   rejected:", s["error"])
        print("   calls:", json.dumps(s["calls"])[:400])

"""Agent construction: one triage agent, one release writer, one child auditor.

The module keeps OpenMinion wiring in one place so ``workflow.py`` stays about
the product logic. It exercises the SDK surfaces named in the hackathon brief:
``APIRuntime``, ``Agent``, ``@tool``, sessions, ``subagent`` and diagnostics.
``Handoff`` was evaluated and deliberately left out of the default path: upstream
issue #774 shows the delegated run cannot be bounded by the target's own timeout.
"""

from __future__ import annotations

import json
import os
from typing import Any

from openminion import Agent, APIRuntime
from openminion.api import subagent

from .models import DuplicateVerdict, ReleaseNotes, TriageSummary
from .prompts import (
    DUPLICATE_INSTRUCTIONS,
    PROMPT_VERSION,
    RELEASE_INSTRUCTIONS,
    TRIAGE_INSTRUCTIONS,
)


def load_runtime(config_path: str, *, data_root: str | None = None) -> APIRuntime:
    """Create one runtime for the whole process (cheap to reuse across agents)."""

    root = data_root or os.environ.get("ISSUE_RADAR_DATA_ROOT", "var/openminion")
    os.makedirs(root, exist_ok=True)
    return APIRuntime.from_config_path(config_path, data_root=root)


def triage_agent(
    runtime: APIRuntime,
    *,
    tools: list[Any],
    session_id: str,
    extra_instructions: str = "",
) -> Agent[Any, str]:
    instructions = TRIAGE_INSTRUCTIONS + (("\n" + extra_instructions) if extra_instructions else "")
    return Agent(
        runtime=runtime,
        agent_id="default",
        name="issue-radar",
        instructions=instructions,
        tools=tools,
        session_id=session_id,
    )


def release_agent(
    runtime: APIRuntime,
    *,
    tools: list[Any],
    session_id: str,
) -> Agent[Any, str]:
    return Agent(
        runtime=runtime,
        agent_id="default",
        name="release-writer",
        instructions=RELEASE_INSTRUCTIONS,
        tools=tools,
        session_id=session_id,
    )


def duplicate_auditor(
    runtime: APIRuntime,
    *,
    left_text: str,
    right_text: str,
    timeout_seconds: int = 240,
) -> DuplicateVerdict:
    """Run the duplicate check as a bounded child agent with isolated context.

    The parent agent exists only to lend its runtime; the child gets its own
    session, its own instructions, and typed output.
    """

    with Agent(
        runtime=runtime,
        agent_id="default",
        name="audit-parent",
        instructions="Delegate duplicate auditing to the child agent.",
        session_id=f"issue-radar-audit-parent",
    ) as parent:
        with subagent(
            parent,
            name="duplicate_auditor",
            instructions=DUPLICATE_INSTRUCTIONS,
            timeout_seconds=timeout_seconds,
        ) as child:
            result = child.run(
                f"ISSUE A\n{left_text}\n\nISSUE B\n{right_text}\n\n"
                "Return only the JSON verdict.",
                timeout_seconds=timeout_seconds,
            )
            return parse_structured_reply(result.text, DuplicateVerdict)


def parse_structured_reply(text: str, model: type[Any]) -> Any:
    """Parse the first JSON object in a reply that validates as ``model``.

    OpenMinion prefixes the final text with ``"<agent-id>: "`` on the console
    channel (upstream #567), the task contract may add a ``task_update`` key, and
    internal JSON such as ``{"freshness": "not_needed"}`` can precede the real
    answer. We therefore scan every top-level object and keep the one that
    validates instead of trusting the first or the largest.
    """

    cleaned = (text or "").strip()
    decoder = json.JSONDecoder()
    index = cleaned.find("{")
    while index != -1:
        try:
            payload, _ = decoder.raw_decode(cleaned[index:])
        except json.JSONDecodeError:
            index = cleaned.find("{", index + 1)
            continue
        if isinstance(payload, dict):
            payload = {
                key: value
                for key, value in payload.items()
                if key not in {"task_update", "task_id"}
            }
            try:
                return model.model_validate(payload)
            except Exception:  # noqa: BLE001 - try the next object
                pass
        index = cleaned.find("{", index + 1)
    raise ValueError(f"no object in the reply validated as {model.__name__}: {text[:200]!r}")


def prompt_versions() -> dict[str, str]:
    return {"triage": PROMPT_VERSION, "release": PROMPT_VERSION}

"""Lower-level issue-draft flow via APIRuntime (no Agent wrapper).

The main CLI uses the high-level ``Agent``. This module shows the same
draft job done one layer down: it builds an ``APIRuntime`` directly from
the project config, constructs the turn payload by hand (the same shape
``Agent._build_payload`` produces), and calls ``run_turn``. The returned
dict carries ``body`` (the draft text), ``metadata`` and ``stats``.

Nothing is ever filed: the runtime only drafts text. Approval is handled
by the caller's ``approval_callback`` (``(tool_name, args, approval_id)
-> bool``) when the draft tool is invoked.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from openminion import APIRuntime

DRAFT_SYSTEM_PROMPT = """You draft GitHub issues for the OpenMinion project.
Given a title and context, write a precise issue body: summary, repro
steps (if a bug), expected vs actual behaviour, and the evidence. Return
the draft as plain text only. Never file, post, or send anything — you
only produce draft text."""


def draft_issue_via_runtime(
    *,
    title: str,
    context: str,
    model: str,
    config_path: Path,
    session_id: str = "minionhelp-draft",
    approval_callback: Callable[[str, dict, str], bool] | None = None,
    timeout_seconds: float = 180.0,
) -> dict[str, Any]:
    """Draft one issue body through APIRuntime directly.

    Returns the raw ``run_turn`` dict (``body`` / ``metadata`` / ``stats``).
    Raises RuntimeError when the runtime returns no canonical body.
    """
    runtime = APIRuntime.from_config_path(str(config_path), logging_mode="interactive")
    try:
        payload: dict[str, Any] = {
            "message": (
                f"Draft a GitHub issue.\nTitle: {title}\n\nContext:\n{context}\n\n"
                "Return the draft issue body as plain text."
            ),
            "session_id": session_id,
            "deliver": False,
            "inbound_metadata": {"caller_handles_delivery": "true"},
            "override_system_prompt": DRAFT_SYSTEM_PROMPT,
            "override_model": model,
            "timeout_seconds": timeout_seconds,
        }
        raw = runtime.run_turn(payload=payload, approval_callback=approval_callback)
    finally:
        try:
            runtime.close()
        except Exception:
            pass
    if not isinstance(raw, dict) or "body" not in raw:
        raise RuntimeError("APIRuntime.run_turn() returned no canonical body")
    return raw

"""Sole module that constructs OpenMinion APIRuntime and Agent instances."""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openminion import Agent, APIRuntime

from promise_ledger.presets import TURN_TIMEOUT_S, write_preset_config

ALLOWED_READ_ONLY_TOOLS = frozenset({"open_commitments", "note_text"})
ALLOWED_APPROVAL_TOOLS = frozenset({"write_nudge"})
_RETRYABLE_ERROR_CODES = frozenset(
    {"RATE_LIMITED", "PROVIDER_UNAVAILABLE", "SERVICE_UNAVAILABLE", "TIMEOUT"}
)


def is_retryable_provider_error(exc: Exception) -> bool:
    """Return True iff exc carries a transient rate-limit or unavailability code/status."""
    code = str(getattr(exc, "code", "") or "").upper()
    if code in _RETRYABLE_ERROR_CODES:
        return True
    status_code = getattr(exc, "status_code", None)
    return status_code in {429, 503}


def make_session_id(ledger_name: str, purpose: str, salt: str) -> str:
    """Generate a fresh session_id per turn to avoid #870/#895 task-condition collisions."""
    digest = hashlib.sha256(f"{ledger_name}:{purpose}:{salt}".encode()).hexdigest()[:12]
    return f"pl:{ledger_name}:{purpose}:{digest}"


def guarded_approval_callback(
    *,
    allow_write_nudge: bool,
    audit_log: list[dict[str, Any]] | None = None,
    prompt_fn: Callable[[str, dict[str, Any], str], bool] | None = None,
) -> Callable[[str, dict[str, Any], str], bool]:
    """Build an OpenMinion approval_callback enforcing strict tool allowlisting.

    Read-only ledger lookups (open_commitments, note_text) are permitted
    while any tool outside ALLOWED_APPROVAL_TOOLS and ALLOWED_READ_ONLY_TOOLS
    is unconditionally denied regardless of OpenMinion's own risk classification.
    """

    def _callback(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        allowed = False
        if tool_name in ALLOWED_READ_ONLY_TOOLS:
            allowed = True
        elif tool_name in ALLOWED_APPROVAL_TOOLS:
            if prompt_fn is not None:
                allowed = bool(prompt_fn(tool_name, args, approval_id))
            else:
                allowed = bool(allow_write_nudge)
        if audit_log is not None:
            audit_log.append(
                {
                    "tool_name": tool_name,
                    "args": dict(args),
                    "approval_id": approval_id,
                    "allowed": allowed,
                }
            )
        return allowed

    return _callback


@dataclass
class RuntimeBundle:
    """Managed APIRuntime with isolated home/data roots and explicit timeout."""

    preset: str
    runtime: APIRuntime
    config_path: Path
    home_root: Path
    data_root: Path
    timeout_seconds: float
    memory_enabled: bool

    def build_agent(
        self,
        *,
        instructions: str,
        session_id: str,
        tools: list[Any] | None = None,
        forced_tools: list[str] | None = None,
        output_type: type[Any] | None = None,
        agent_id: str = "ledger",
    ) -> Agent[Any]:
        return Agent(
            instructions=instructions,
            output_type=output_type,
            runtime=self.runtime,
            agent_id=agent_id,
            tools=tools if tools is not None else [],
            forced_tools=forced_tools,
            session_id=session_id,
        )

    def close(self) -> None:
        self.runtime.close()

    def __enter__(self) -> RuntimeBundle:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


def open_runtime(
    preset: str,
    *,
    data_dir: Path,
    memory_enabled: bool = False,
    model_override: str | None = None,
    base_url_override: str | None = None,
    api_key_override: str | None = None,
) -> RuntimeBundle:
    """Create an isolated APIRuntime for extraction (memory=False) or recall (memory=True)."""
    if preset not in TURN_TIMEOUT_S:
        raise ValueError(f"Unsupported preset: {preset!r}")

    suffix = "recall" if memory_enabled else "extract"
    preset_root = data_dir / preset / suffix
    home_root = preset_root / "home"
    data_root = preset_root / "data"
    home_root.mkdir(parents=True, exist_ok=True)
    data_root.mkdir(parents=True, exist_ok=True)

    cfg_path = write_preset_config(
        preset,
        preset_root=preset_root,
        memory_enabled=memory_enabled,
        model_override=model_override,
        base_url_override=base_url_override,
        api_key_override=api_key_override,
    )
    rt = APIRuntime.from_config_path(
        cfg_path,
        home_root=home_root,
        data_root=data_root,
    )
    return RuntimeBundle(
        preset=preset,
        runtime=rt,
        config_path=cfg_path,
        home_root=home_root,
        data_root=data_root,
        timeout_seconds=TURN_TIMEOUT_S[preset],
        memory_enabled=memory_enabled,
    )

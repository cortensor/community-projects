"""OpenMinion 0.1.25 runtime, session, approval, and diagnostics orchestration."""

from __future__ import annotations

import json
import os
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openminion import (
    APIRuntime,
    Agent,
    AgentRunResult,
    MemoryBundle,
    OpenMinionConfig,
    ProviderError,
    TurnTimeoutError,
)
from openminion.base.config.core import AgentProfileConfig, StorageConfig

from .tools import ALL_TOOLS

SYSTEM_INSTRUCTIONS = """You are Cortensor PR Guardian, a concise and rigorous release-readiness engineer for Cortensor & OpenMinion 0.1.x projects.

When asked to audit a project directory:
1. Call `scan_repo_structure`, `audit_secrets_and_hygiene`, and `inspect_openminion_usage` first (all are READ_ONLY).
2. If tests exist and the user asks for full verification, call `run_offline_test_suite`.
3. Only call `write_readiness_report` when the user explicitly asks to save a Markdown report (this triggers OpenMinion's write-approval gate).
4. Return a crisp Markdown summary with:
   - Overall Readiness Verdict (READY / NEEDS FIXES)
   - Checklist table (Structure, Secrets Hygiene, OpenMinion SDK Usage, Offline Tests)
   - Concrete, numbered action items for any gaps found
   - Suggested `[Hackathon #5]` PR title if ready.
"""


@dataclass
class ApprovalLogEntry:
    tool_name: str
    decision: str
    reason: str


@dataclass
class GuardianRunOutput:
    text: str
    session_id: str | None
    run_id: str | None
    run_state: str | None
    approvals: list[ApprovalLogEntry] = field(default_factory=list)
    diagnostics: dict[str, Any] = field(default_factory=dict)


def build_echo_config(db_path: Path) -> OpenMinionConfig:
    """Create a deterministic offline OpenMinionConfig backed by the echo provider."""
    db_path.parent.mkdir(parents=True, exist_ok=True)
    return OpenMinionConfig(
        default_agent="pr_guardian",
        storage=StorageConfig(path=str(db_path)),
        agents={
            "pr_guardian": AgentProfileConfig(
                name="pr_guardian",
                role="Release & Hackathon PR Readiness Auditor",
                provider="echo",
            )
        },
    )


def create_runtime(config_path: str | None = None, echo_db_path: Path | None = None) -> APIRuntime:
    """Initialize an OpenMinion APIRuntime from a config file or deterministic echo config."""
    if config_path:
        return APIRuntime.from_config_path(config_path)
    db_file = echo_db_path or (Path.cwd() / ".openminion_local" / "guardian_echo.db")
    runtime_root = db_file.parent.resolve()
    runtime_root.mkdir(parents=True, exist_ok=True)
    cfg = build_echo_config(db_file)
    return APIRuntime.from_config(config=cfg, home_root=runtime_root, data_root=runtime_root)


def build_memory_bundle(repo_path: str) -> MemoryBundle:
    """Construct a structured OpenMinion MemoryBundle describing Hackathon #5 rules."""
    return MemoryBundle(
        items=[
            {
                "kind": "policy",
                "title": "Cortensor Hackathon #5 Required Files",
                "content": (
                    "Target repo: cortensor/community-projects under apps/<project-name>/. "
                    "Required docs: README.md, STATUS.md, RELEASE.md, BUILDING_BLOCKS_TESTED.md, "
                    "WHAT_WE_LEARNED.md, tests/, .gitignore, MIT license."
                ),
            },
            {
                "kind": "context",
                "title": "Audit Target",
                "content": f"Active repository audit path: {Path(repo_path).resolve()}",
            },
        ],
        metadata={"source": "cortensor-pr-guardian", "sdk_target": "openminion==0.1.25"},
    )


def collect_runtime_diagnostics(runtime: APIRuntime) -> dict[str, Any]:
    """Safely collect OpenMinion APIRuntime diagnostics for observability and demos."""
    snapshot: dict[str, Any] = {}
    for key, fn in (
        ("registered_agents", runtime.list_registered_agents),
        ("runtime_posture", runtime.runtime_posture),
        ("tool_inventory", runtime.tool_inventory_report),
    ):
        try:
            val = fn()
            # Ensure JSON-serializable summary
            snapshot[key] = json.loads(json.dumps(val, default=str))
        except Exception as exc:  # pragma: no cover - defensive diagnostics capture
            snapshot[key] = {"error": f"{type(exc).__name__}: {exc}"}
    return snapshot


def make_approval_callback(auto_approve_writes: bool, log_sink: list[ApprovalLogEntry]):
    """Build an OpenMinion approval_callback for write-scoped tools."""

    def _callback(request: Any) -> str:
        tool_name = str(getattr(request, "tool_name", None) or getattr(request, "name", "unknown_tool"))
        if auto_approve_writes:
            log_sink.append(ApprovalLogEntry(tool_name=tool_name, decision="allow_once", reason="auto-approved via flag"))
            return "allow_once"

        # Interactive prompt when running in a TTY; safe deny in non-interactive shells
        if os.isatty(0):
            answer = input(f"[OpenMinion Approval] Allow write tool '{tool_name}'? [y/N]: ").strip().lower()
            if answer in {"y", "yes"}:
                log_sink.append(ApprovalLogEntry(tool_name=tool_name, decision="allow_once", reason="operator approved"))
                return "allow_once"
        log_sink.append(ApprovalLogEntry(tool_name=tool_name, decision="deny", reason="operator denied / non-interactive"))
        return "deny"

    return _callback


def run_guardian_audit(
    prompt: str,
    *,
    repo_path: str = ".",
    config_path: str | None = None,
    session_id: str = "pr-guardian-session",
    timeout_seconds: float = 90.0,
    auto_approve_writes: bool = False,
    include_diagnostics: bool = True,
    echo_db_path: Path | None = None,
) -> GuardianRunOutput:
    """Execute a single turn of Cortensor PR Guardian via OpenMinion Agent + APIRuntime."""
    runtime = create_runtime(config_path=config_path, echo_db_path=echo_db_path)
    approvals: list[ApprovalLogEntry] = []
    memory_bundle = build_memory_bundle(repo_path)

    full_instructions = (
        SYSTEM_INSTRUCTIONS
        + "\n\nActive Memory Bundle:\n"
        + json.dumps(memory_bundle.items, indent=2)
    )

    forced = [
        "scan_repo_structure",
        "audit_secrets_and_hygiene",
        "inspect_openminion_usage",
        "run_offline_test_suite",
    ]
    if auto_approve_writes:
        forced.append("write_readiness_report")

    try:
        with Agent(
            name="cortensor-pr-guardian",
            agent_id="pr_guardian",
            instructions=full_instructions,
            runtime=runtime,
            tools=ALL_TOOLS,
            forced_tools=forced,
            session_id=session_id,
        ) as agent:
            result: AgentRunResult[Any] = agent.run(
                prompt,
                session_id=session_id,
                timeout_seconds=timeout_seconds,
                approval_callback=make_approval_callback(auto_approve_writes, approvals),
            )
            diagnostics = collect_runtime_diagnostics(runtime) if include_diagnostics else {}
            return GuardianRunOutput(
                text=result.text,
                session_id=result.session_id,
                run_id=result.run_id,
                run_state=result.run_state,
                approvals=approvals,
                diagnostics=diagnostics,
            )
    except (ProviderError, TurnTimeoutError) as exc:
        raise RuntimeError(f"OpenMinion agent run failed ({type(exc).__name__}): {exc}") from exc
    finally:
        try:
            runtime.close()
        except Exception:
            pass

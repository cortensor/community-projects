"""OpenMinion 0.1.26 Agent orchestration, persistent sessions, MemoryBundle, and diagnostics."""

from __future__ import annotations

from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

from openminion import Agent, APIRuntime, MemoryBundle
from openminion.modules.memory.portability import load_bundle, save_bundle

from minion_guard.config import GuardProviderSettings, build_openminion_config
from minion_guard.policy import ApprovalGate
from minion_guard.tools import WorkspaceContext, build_audit_tools

_SYSTEM_INSTRUCTIONS = """You are minion-guard, a concise Cortensor and OpenMinion 0.1.26 workspace auditor.

Available workspace tools:
- scan_workspace_layout: inspect directory layout and key files.
- audit_secret_hygiene: scan files for potential credential patterns (redacted previews only).
- inspect_openminion_config: parse and validate openminion.yaml configuration.
- probe_router_health: check HTTP health of a concrete router or API URL.
- write_audit_report: write the final prioritized Markdown audit report to disk.

Workflow:
1. All tools operate relative to the target root using subpath="." and config_path="openminion.yaml" (NEVER pass the workspace folder name as subpath).
2. Call tools one at a time in sequence (never parallel calls):
   - scan_workspace_layout(subpath=".")
   - audit_secret_hygiene(subpath=".")
   - inspect_openminion_config(config_path="openminion.yaml")
   - probe_router_health(url=...) ONLY if a concrete URL is given in the user request
   - write_audit_report(filename="audit_report.md", markdown_content=...) with prioritized CRITICAL/HIGH/MEDIUM/LOW findings and zero raw secrets.
3. For any follow-up turn asking for a summary without tools, answer directly in plain Markdown text without calling any tool."""


@dataclass(frozen=True)
class AuditExecutionResult:
    """Captured multi-turn result and sanitized diagnostics trace."""

    session_id: str
    turn1_text: str
    turn1_stats: dict[str, Any]
    turn1_tool_calls: int
    turn1_tool_verified: str
    turn2_text: str | None
    turn2_stats: dict[str, Any] | None
    report_path: str | None
    trace_path: str
    bundle_path: str
    approval_summary: dict[str, Any]


def _extract_safe_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    """Keep deterministic, non-secret run metadata fields from AgentRunResult."""
    keys = (
        "thread_id",
        "tool_execution_count",
        "tool_verified",
        "tool_results",
        "agent_id",
    )
    out: dict[str, Any] = {}
    for k in keys:
        if k in metadata:
            val = metadata[k]
            if k == "tool_results" and isinstance(val, str) and len(val) > 2000:
                val = val[:1997] + "..."
            out[k] = val
    return out


def collect_runtime_diagnostics(
    *,
    settings: GuardProviderSettings,
    storage_root: Path,
    skills_dir: Path | None = None,
) -> dict[str, Any]:
    """Collect sanitized OpenMinion APIRuntime posture, capabilities, and tool readiness."""
    storage_root.mkdir(parents=True, exist_ok=True)
    cfg = build_openminion_config(
        storage_root=storage_root,
        settings=settings,
        skills_dir=skills_dir,
    )
    runtime = APIRuntime.from_config(
        config=cfg,
        home_root=storage_root,
        data_root=storage_root,
    )
    try:
        # Context-manager Note: APIRuntime has close() without __enter__/__exit__ in 0.1.26 (#1134).
        posture = runtime.runtime_posture()
        capability = runtime.capability_report()
        tools = runtime.tool_inventory_report(readiness=True)
        return {
            "ok": True,
            "openminion_version": posture.get("version") or "0.1.26",
            "provider": settings.to_safe_dict(),
            "posture_keys": sorted(posture.keys()),
            "canonical_turn_path": posture.get("canonical_turn_path"),
            "capability_agent": capability.get("agent_id"),
            "builtin_tools_count": len(tools),
            "ready_tools_count": sum(1 for t in tools if t.get("ready", True)),
        }
    finally:
        runtime.close()


def run_live_audit(
    *,
    target_root: Path,
    output_root: Path,
    settings: GuardProviderSettings,
    session_id: str = "minion-guard-session",
    approve_mode: str = "approve_writes",
    followup: bool = False,
    probe_url: str | None = None,
    skills_dir: Path | None = None,
    runtime_home: Path | None = None,
) -> AuditExecutionResult:
    """Execute a real OpenMinion Agent workspace audit (plus optional resume=True follow-up)."""
    resolved_target = target_root.resolve()
    resolved_output = output_root.resolve()
    resolved_output.mkdir(parents=True, exist_ok=True)

    storage_root = (runtime_home or (resolved_output / ".openminion_state")).resolve()
    storage_root.mkdir(parents=True, exist_ok=True)

    cfg = build_openminion_config(
        storage_root=storage_root,
        settings=settings,
        skills_dir=skills_dir,
    )
    ctx = WorkspaceContext(target_root=resolved_target, output_root=resolved_output)
    domain_tools = build_audit_tools(ctx)
    gate = ApprovalGate(mode=approve_mode)

    runtime = APIRuntime.from_config(
        config=cfg,
        home_root=storage_root,
        data_root=storage_root,
    )
    try:
        posture = runtime.runtime_posture()
        prompt_parts = [
            "Audit the target workspace root and write the audit report.",
        ]
        if probe_url:
            prompt_parts.append(f"Also check {probe_url}.")
        turn1_prompt = " ".join(prompt_parts)

        active_session_id = session_id
        turn1 = None
        for attempt in range(3):
            active_session_id = session_id if attempt == 0 else f"{session_id}-r{attempt}"
            agent = Agent(
                name="minion-guard",
                agent_id="minion-guard",
                instructions=_SYSTEM_INSTRUCTIONS,
                runtime=runtime,
                tools=domain_tools,
                session_id=active_session_id,
            )
            turn1 = agent.run(
                turn1_prompt,
                session_id=active_session_id,
                approval_callback=gate,
                timeout_seconds=180.0,
            )
            no_tools = int(turn1.stats.get("tool_calls", 0) or 0) == 0
            if not (no_tools and "could not safely update the task conditions" in turn1.text.lower()):
                break
        assert turn1 is not None

        turn2 = None
        if followup:
            turn2 = agent.run(
                "Reply directly in plain Markdown prose with no tool calls: list a 3-bullet "
                "concrete release-blocker remediation checklist citing the exact files and config warnings found.",
                session_id=active_session_id,
                resume=True,
                approval_callback=gate,
                timeout_seconds=120.0,
            )

        # Export portable MemoryBundle snapshot of this audit run
        bundle_items = [
            {
                "type": "audit_summary",
                "workspace": resolved_target.name,
                "session_id": active_session_id,
                "run_id": turn1.run_id,
                "approval_mode": gate.mode,
                "findings_preview": turn1.text[:600],
            }
        ]
        if turn2 is not None:
            bundle_items.append(
                {
                    "type": "followup_checklist",
                    "session_id": active_session_id,
                    "run_id": turn2.run_id,
                    "checklist_preview": turn2.text[:600],
                }
            )
        bundle = MemoryBundle(
            items=bundle_items,
            metadata={
                "app": "minion-guard",
                "openminion_version": posture.get("version") or "0.1.26",
                "exported_at_utc": datetime.now(timezone.utc).isoformat(),
            },
        )
        bundle_path = resolved_output / "audit_memory_bundle.json"
        save_bundle(bundle, bundle_path)
        reloaded = load_bundle(bundle_path)

        report_candidate = resolved_output / "audit_report.md"
        report_written = str(report_candidate) if report_candidate.exists() else None

        trace_payload = {
            "timestamp_utc": datetime.now(timezone.utc).isoformat(),
            "workspace": resolved_target.name,
            "session_id": active_session_id,
            "provider": settings.to_safe_dict(),
            "runtime_posture_keys": sorted(posture.keys()),
            "turn1": {
                "run_id": turn1.run_id,
                "run_state": turn1.run_state,
                "thread_id": turn1.thread_id,
                "stats": turn1.stats,
                "metadata": _extract_safe_metadata(turn1.metadata),
                "text_preview": turn1.text[:1200],
            },
            "turn2_resume": (
                {
                    "run_id": turn2.run_id,
                    "run_state": turn2.run_state,
                    "thread_id": turn2.thread_id,
                    "stats": turn2.stats,
                    "metadata": _extract_safe_metadata(turn2.metadata),
                    "text_preview": turn2.text[:1200],
                }
                if turn2 is not None
                else None
            ),
            "memory_bundle": {
                "path": str(bundle_path),
                "version": reloaded.version,
                "item_count": len(reloaded.items),
            },
            "approvals": gate.summary(),
            "report_written": report_written is not None,
        }
        trace_path = resolved_output / "trace.json"
        trace_path.write_text(json.dumps(trace_payload, indent=2), encoding="utf-8")

        return AuditExecutionResult(
            session_id=active_session_id,
            turn1_text=turn1.text,
            turn1_stats=dict(turn1.stats),
            turn1_tool_calls=int(turn1.stats.get("tool_calls", 0) or 0),
            turn1_tool_verified=str(turn1.metadata.get("tool_verified", "")),
            turn2_text=turn2.text if turn2 is not None else None,
            turn2_stats=dict(turn2.stats) if turn2 is not None else None,
            report_path=report_written,
            trace_path=str(trace_path),
            bundle_path=str(bundle_path),
            approval_summary=gate.summary(),
        )
    finally:
        runtime.close()

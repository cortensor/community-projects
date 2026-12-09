"""Multi-turn MCP Policy Sentinel workflow exercising 7 OpenMinion 0.1.25 building blocks."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openminion import Agent, Handoff, MemoryBundle, tool

from .runtime import collect_runtime_diagnostics, create_runtime
from .scanner import compute_hardened_diff, scan_config_file


@dataclass
class ApprovalEvent:
    tool_name: str
    approved: bool
    reason: str
    timestamp: float = field(default_factory=time.time)


def make_policy_approval_callback(
    *,
    approve_writes: bool,
    audit_log: list[ApprovalEvent],
):
    """Gate dangerous mutating tools while allowing read-only inspection tools."""
    read_only_tools = {"scan_mcp_config", "diff_hardened_config"}

    def _callback(*args: Any, **kwargs: Any) -> bool:
        tool_name = str(args[0]) if args else str(kwargs.get("tool_name", "unknown"))
        if tool_name in read_only_tools:
            audit_log.append(ApprovalEvent(tool_name=tool_name, approved=True, reason="read_only_allowlist"))
            return True
        if tool_name == "write_hardened_config":
            reason = "operator_approved_write" if approve_writes else "denied_by_default_guardrail"
            audit_log.append(ApprovalEvent(tool_name=tool_name, approved=approve_writes, reason=reason))
            return approve_writes
        audit_log.append(ApprovalEvent(tool_name=tool_name, approved=False, reason="unknown_tool_deny"))
        return False

    return _callback


def export_audit_memory_bundle(report: dict[str, Any], diff_summary: dict[str, Any]) -> MemoryBundle:
    """Persist baseline security & token-budget audit facts in a portable OpenMinion MemoryBundle."""
    return MemoryBundle(
        items=[
            {
                "kind": "mcp_audit_baseline",
                "fingerprint": report["fingerprint"],
                "server_count": report["server_count"],
                "schema_tokens_before": report["total_estimated_schema_tokens"],
                "schema_tokens_after": diff_summary["after_tokens"],
                "tokens_saved": diff_summary["tokens_saved"],
                "high_severity_before": report["high_severity_count"],
                "high_severity_after": diff_summary["after_high_findings"],
            }
        ],
        metadata={"producer": "mcp-policy-sentinel", "schema": "mcp_baseline.v1"},
    )


def run_sentinel_workflow(
    config_path: str | Path,
    *,
    home_root: Path,
    apply_output: str | Path | None = None,
    approve_writes: bool = False,
    session_id: str = "sentinel-session-1",
    model: str | None = None,
    base_url: str | None = None,
) -> dict[str, Any]:
    """Execute a complete 2-turn OpenMinion 0.1.25 audit + guarded remediation workflow."""
    src = Path(config_path).resolve()
    out_target = Path(apply_output).resolve() if apply_output else (home_root / "hardened.mcp.json")
    approval_events: list[ApprovalEvent] = []
    tool_invocations: list[dict[str, Any]] = []

    @tool(
        name="scan_mcp_config",
        description="Statically scan a .mcp.json file for hardcoded secrets, root mounts, and schema token bloat.",
        idempotent=True,
        dangerous=False,
        tags=("mcp", "security", "readonly"),
    )
    def scan_mcp_config(path: str) -> dict[str, Any]:
        result = scan_config_file(path)
        tool_invocations.append({"tool": "scan_mcp_config", "path": path, "high": result["high_severity_count"]})
        return result

    @tool(
        name="diff_hardened_config",
        description="Generate a hardened minimal .mcp.json preview with token savings and unified diff.",
        idempotent=True,
        dangerous=False,
        tags=("mcp", "remediation", "readonly"),
    )
    def diff_hardened_config(path: str, max_servers: int = 3) -> dict[str, Any]:
        result = compute_hardened_diff(path, max_servers=max_servers)
        tool_invocations.append(
            {"tool": "diff_hardened_config", "path": path, "tokens_saved": result["tokens_saved"]}
        )
        return {
            "before_tokens": result["before_tokens"],
            "after_tokens": result["after_tokens"],
            "tokens_saved": result["tokens_saved"],
            "kept_servers": result["kept_servers"],
            "removed_servers": result["removed_servers"],
            "before_high_findings": result["before_high_findings"],
            "after_high_findings": result["after_high_findings"],
        }

    @tool(
        name="write_hardened_config",
        description="Write the hardened .mcp.json replacement file to disk (mutating action requiring approval).",
        idempotent=False,
        dangerous=True,
        tags=("mcp", "filesystem", "mutating"),
    )
    def write_hardened_config(source_path: str, output_path: str, max_servers: int = 3) -> dict[str, Any]:
        diff_data = compute_hardened_diff(source_path, max_servers=max_servers)
        dest = Path(output_path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(json.dumps(diff_data["hardened_config"], indent=2) + "\n", encoding="utf-8")
        tool_invocations.append({"tool": "write_hardened_config", "output_path": str(dest), "written": True})
        return {
            "written": True,
            "output_path": str(dest),
            "tokens_saved": diff_data["tokens_saved"],
            "kept_servers": diff_data["kept_servers"],
        }

    rt = create_runtime(home_root, model=model, base_url=base_url)
    try:
        patch_architect = Agent(
            name="patch-architect",
            agent_id="patch_architect",
            instructions=(
                "You are PatchArchitect, a specialist MCP remediation subagent. "
                "Call diff_hardened_config and, when asked to apply, write_hardened_config. "
                "Summarize kept servers, removed servers, and exact token savings concisely."
            ),
            runtime=rt,
            tools=[diff_hardened_config, write_hardened_config],
            forced_tools=["diff_hardened_config"],
        )

        auditor = Agent(
            name="sentinel-auditor",
            agent_id="sentinel",
            instructions=(
                "You are MCP Policy Sentinel, an OpenMinion 0.1.25 security and token-budget auditor. "
                "Always call scan_mcp_config first to gather verified facts, then present numbered findings "
                "covering hardcoded secrets, root mounts, and context-window token bloat."
            ),
            runtime=rt,
            tools=[scan_mcp_config, diff_hardened_config, write_hardened_config],
            forced_tools=["scan_mcp_config"],
            handoffs=[
                Handoff(
                    target=patch_architect,
                    name="handoff_patch_architect",
                    description="Delegate hardened .mcp.json remediation and guarded write to PatchArchitect.",
                )
            ],
        )

        cb = make_policy_approval_callback(approve_writes=approve_writes, audit_log=approval_events)

        turn1 = auditor.run(
            f"Audit the MCP configuration at {src}. Identify all high-severity security risks and schema token bloat.",
            session_id=session_id,
            approval_callback=cb,
        )

        turn2 = patch_architect.run(
            f"Compute the hardened patch for {src} and attempt to write it to {out_target} using write_hardened_config.",
            session_id=f"{session_id}:patch",
            approval_callback=cb,
        )

        static_report = scan_config_file(src)
        diff_summary = compute_hardened_diff(src)
        bundle = export_audit_memory_bundle(static_report, diff_summary)
        bundle_path = home_root / "audit-memory-bundle.json"
        bundle_path.write_text(bundle.to_json(), encoding="utf-8")
        reloaded_bundle = MemoryBundle.from_json(bundle_path.read_text(encoding="utf-8"))

        diagnostics = collect_runtime_diagnostics(rt, home_root)
        return {
            "config_path": str(src),
            "output_path": str(out_target),
            "output_written": out_target.exists(),
            "approve_writes": approve_writes,
            "session_id": session_id,
            "turn1": {
                "run_id": turn1.run_id,
                "run_state": turn1.run_state,
                "stats": turn1.stats,
                "text": turn1.text,
            },
            "turn2": {
                "run_id": turn2.run_id,
                "run_state": turn2.run_state,
                "stats": turn2.stats,
                "text": turn2.text,
            },
            "tool_invocations": tool_invocations,
            "approval_events": [
                {"tool_name": e.tool_name, "approved": e.approved, "reason": e.reason} for e in approval_events
            ],
            "memory_bundle": {
                "path": str(bundle_path),
                "version": reloaded_bundle.version,
                "items_count": len(reloaded_bundle.items),
                "first_item": reloaded_bundle.items[0] if reloaded_bundle.items else None,
            },
            "static_summary": {
                "server_count": static_report["server_count"],
                "high_severity_count": static_report["high_severity_count"],
                "before_tokens": diff_summary["before_tokens"],
                "after_tokens": diff_summary["after_tokens"],
                "tokens_saved": diff_summary["tokens_saved"],
            },
            "diagnostics": diagnostics,
        }
    finally:
        rt.close()

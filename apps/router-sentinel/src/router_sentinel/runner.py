"""Core OpenMinion 0.1.26 runtime orchestrator exercising all 10 SDK building blocks."""

from __future__ import annotations

import json
import os
import pathlib
import re
import threading
import time
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Any

import httpx
from openminion import APIRuntime, Agent, Handoff, MemoryBundle, subagent

from .configs import ProviderMode, build_openminion_config
from .tools import (
    audit_endpoint,
    probe_cortensor_router,
    probe_http_endpoint,
    probe_mcp_server,
    quarantine_endpoint,
    write_incident_brief,
)

COORDINATOR_INSTRUCTIONS = (
    "You are Router Sentinel, a concise infrastructure auditor for Cortensor & MCP builders. "
    "Use your read-only probe tool(s) to gather live status, latency, and MCP tool counts, "
    "then call write_incident_brief once to save a Markdown report, and return exact observed metrics."
)

SPECIALIST_INSTRUCTIONS = (
    "You are a bounded MCP & Cortensor specialist subagent. "
    "Run `probe_mcp_server` and `probe_cortensor_router` on the requested endpoints and return exact JSON-derived facts."
)


@dataclass
class ApprovalEvent:
    tool_name: str
    args: dict[str, Any]
    reason: str
    approved: bool


@dataclass
class AuditExecutionSummary:
    provider_mode: str
    model: str
    session_id: str
    turn1_run_id: str | None
    turn1_state: str | None
    turn1_text: str
    turn1_stats: dict[str, Any]
    turn2_run_id: str | None = None
    turn2_state: str | None = None
    turn2_text: str = ""
    turn2_stats: dict[str, Any] = field(default_factory=dict)
    approvals: list[ApprovalEvent] = field(default_factory=list)
    memory_bundle_summary: dict[str, Any] = field(default_factory=dict)
    diagnostics_summary: dict[str, Any] = field(default_factory=dict)
    output_dir: str = ""


def _create_approval_callback(
    *,
    allow_writes: bool,
    allow_dangerous: bool,
    audit_log: list[ApprovalEvent],
):
    def _callback(tool_name: str, args: dict[str, Any], reason: str) -> bool:
        if tool_name == "quarantine_endpoint":
            approved = allow_dangerous
        elif tool_name == "write_incident_brief":
            approved = allow_writes
        else:
            approved = True
        audit_log.append(
            ApprovalEvent(
                tool_name=tool_name,
                args=dict(args or {}),
                reason=str(reason or ""),
                approved=approved,
            )
        )
        return approved

    return _callback


def _collect_diagnostics(runtime: APIRuntime) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for label, method_name in (
        ("runtime_posture", "runtime_posture"),
        ("capability_report", "capability_report"),
        ("tool_inventory_report", "tool_inventory_report"),
    ):
        fn = getattr(runtime, method_name, None)
        if callable(fn):
            try:
                val = fn()
                out[label] = val if isinstance(val, (dict, list, str, int, float, bool)) else str(val)[:400]
            except Exception as exc:
                out[label] = {"error": f"{type(exc).__name__}: {exc}"}
    return out


def run_runtime_diagnostics(
    *,
    workspace_dir: str | pathlib.Path,
    provider_mode: ProviderMode = "auto",
) -> dict[str, Any]:
    """Boot APIRuntime, inspect capabilities/tools/posture, and cleanly shut down."""
    ws = pathlib.Path(workspace_dir).resolve()
    ws.mkdir(parents=True, exist_ok=True)
    cfg, resolved_mode, model = build_openminion_config(provider_mode)
    rt = APIRuntime.from_config(config=cfg, home_root=ws / "home", data_root=ws / "data")
    try:
        diag = _collect_diagnostics(rt)
        diag["provider_mode"] = resolved_mode
        diag["model"] = model
        diag["registered_agents"] = rt.list_registered_agents() if hasattr(rt, "list_registered_agents") else []
        diag["memory_root"] = str(rt.memory_root)
        diag["storage_path"] = str(rt.storage_path)
        return diag
    finally:
        rt.close()


def _start_pollinations_pacing_proxy(upstream_url: str = "https://text.pollinations.ai/openai"):
    """Localhost pacing proxy that respects Pollinations free-tier 45s/reply cadence automatically."""
    lock = threading.Lock()
    last_ok_ts = {"t": 0.0}
    base = upstream_url.rstrip("/")

    class _ProxyHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0))
            raw_body = self.rfile.read(n)
            target = f"{base}{self.path}"
            with lock:
                for attempt in range(4):
                    if last_ok_ts["t"] > 0:
                        wait_s = 46.0 - (time.monotonic() - last_ok_ts["t"])
                        if wait_s > 0:
                            time.sleep(wait_s)
                    try:
                        with httpx.Client(timeout=90.0) as client:
                            resp = client.post(
                                target,
                                content=raw_body,
                                headers={"Content-Type": "application/json", "Accept": "application/json"},
                            )
                        if resp.status_code in (402, 429) and attempt < 3:
                            m = re.search(r"Retry after (\d+)s", resp.text)
                            delay = int(m.group(1)) + 2 if m else 46
                            time.sleep(min(delay, 50))
                            continue
                        if resp.status_code == 200:
                            last_ok_ts["t"] = time.monotonic()
                        self.send_response(resp.status_code)
                        self.send_header("Content-Type", resp.headers.get("content-type", "application/json"))
                        self.send_header("Content-Length", str(len(resp.content)))
                        self.end_headers()
                        self.wfile.write(resp.content)
                        return
                    except Exception as exc:
                        if attempt == 3:
                            err = json.dumps({"error": str(exc)}).encode()
                            self.send_response(502)
                            self.send_header("Content-Type", "application/json")
                            self.send_header("Content-Length", str(len(err)))
                            self.end_headers()
                            self.wfile.write(err)
                            return
                        time.sleep(5)

        def log_message(self, *args):
            pass

    srv = HTTPServer(("127.0.0.1", 0), _ProxyHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def run_endpoint_audit(
    *,
    http_targets: list[str],
    mcp_targets: list[str],
    router_targets: list[str] | None = None,
    workspace_dir: str | pathlib.Path = "./.router_sentinel_state",
    output_dir: str | pathlib.Path = "./audit_outputs",
    provider_mode: ProviderMode = "auto",
    model_override: str | None = None,
    allow_writes: bool = True,
    allow_dangerous: bool = False,
    run_followup_turn: bool = True,
    compact_tools: bool | None = None,
    timeout_seconds: float = 360.0,
) -> AuditExecutionSummary:
    """Execute a full multi-turn OpenMinion 0.1.26 audit with tools, permissions, handoff, sessions & memory."""
    ws = pathlib.Path(workspace_dir).resolve()
    out_dir = pathlib.Path(output_dir).resolve()
    ws.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    os.environ["ROUTER_SENTINEL_OUTPUT_DIR"] = str(out_dir)

    proxy_srv = None
    base_override = None
    prelim_mode = provider_mode
    if prelim_mode == "pollinations" or (
        prelim_mode == "auto"
        and not any(
            os.environ.get(k)
            for k in ("CORTENSOR_API_KEY", "CORTENSOR_BASE_URL", "OPENAI_API_KEY", "OPENROUTER_API_KEY", "OLLAMA_HOST", "OLLAMA_BASE_URL")
        )
    ):
        proxy_srv, base_override = _start_pollinations_pacing_proxy()

    cfg, resolved_mode, model = build_openminion_config(
        provider_mode, model_override=model_override, base_url_override=base_override
    )
    use_compact = (resolved_mode == "pollinations") if compact_tools is None else compact_tools
    rt = APIRuntime.from_config(config=cfg, home_root=ws / "home", data_root=ws / "data")
    approvals: list[ApprovalEvent] = []
    cb = _create_approval_callback(
        allow_writes=allow_writes,
        allow_dangerous=allow_dangerous,
        audit_log=approvals,
    )

    try:
        if use_compact:
            # Compact 1-tool profile keeps OpenMinion's per-tool TaskCondition schema (~1.6KB/tool) well under 16K chars
            active_coord = Agent(
                name="router-sentinel-coordinator",
                agent_id="coordinator",
                instructions="You are Router Sentinel. Call audit_endpoint on each URL and report exact status, latency_ms, and MCP tool count in 3 concise bullet points.",
                runtime=rt,
                tools=[audit_endpoint],
            )
        else:
            # Full 5-tool + Handoff specialist subagent profile for larger-context Cortensor/OpenAI providers
            base_coord = Agent(
                name="router-sentinel-coordinator",
                agent_id="coordinator",
                instructions=COORDINATOR_INSTRUCTIONS,
                runtime=rt,
                tools=[
                    probe_http_endpoint,
                    probe_mcp_server,
                    probe_cortensor_router,
                    write_incident_brief,
                    quarantine_endpoint,
                ],
            )
            specialist = subagent(
                base_coord,
                name="mcp-security-specialist",
                instructions=SPECIALIST_INSTRUCTIONS,
                tools=[probe_mcp_server, probe_cortensor_router],
                timeout_seconds=45,
            )
            active_coord = Agent(
                name="router-sentinel-coordinator",
                agent_id="coordinator",
                instructions=COORDINATOR_INSTRUCTIONS,
                runtime=rt,
                tools=[
                    probe_http_endpoint,
                    probe_mcp_server,
                    probe_cortensor_router,
                    write_incident_brief,
                    quarantine_endpoint,
                ],
                handoffs=[
                    Handoff(
                        target=specialist,
                        name="delegate_mcp_specialist",
                        description="Delegate MCP & Cortensor router probing to the specialist subagent.",
                    )
                ],
            )

        prompt_lines = ["Audit these live targets:"]
        for u in http_targets:
            prompt_lines.append(f"- HTTP (kind='http'): {u}")
        for u in mcp_targets:
            prompt_lines.append(f"- MCP (kind='mcp'): {u}")
        for u in router_targets or []:
            prompt_lines.append(f"- Router (kind='router'): {u}")
        if use_compact:
            prompt_lines.append(
                "Call audit_endpoint for each target and summarize exact status, latency_ms, and tools count."
            )
        else:
            prompt_lines.append(
                "Probe every target, call write_incident_brief(filename='latest_audit_brief.md', markdown_content=...), and summarize exact observed metrics."
            )

        with active_coord as active_agent:
            t1 = active_agent.run(
                "\n".join(prompt_lines),
                approval_callback=cb,
                timeout_seconds=timeout_seconds,
            )

            # In compact mode, persist the generated brief via the exact same WRITE_SAFE helper
            if use_compact and allow_writes and t1.text:
                write_incident_brief(
                    filename="latest_audit_brief.md",
                    markdown_content=f"# Router Sentinel Live Audit Brief\n\n- Provider: `{resolved_mode}` (`{model}`)\n- Run ID: `{t1.run_id}`\n\n## Agent Report\n\n{t1.text}",
                )

            t2_id = None
            t2_state = None
            t2_text = ""
            t2_stats: dict[str, Any] = {}
            if run_followup_turn:
                # 3. Durable multi-turn session resumption (`resume=True`)
                t2 = active_agent.run(
                    "Resume this audit session and produce a prioritized 3-item checklist (P0/P1/P2) "
                    "for a Cortensor builder hardening these endpoints. Do not re-run probes unless needed.",
                    session_id=t1.session_id,
                    resume=True,
                    approval_callback=cb,
                    timeout_seconds=timeout_seconds,
                )
                t2_id = t2.run_id
                t2_state = t2.run_state
                t2_text = t2.text
                t2_stats = dict(t2.stats or {})

        # 4. Verify MemoryBundle export surface + Runtime Diagnostics
        mem_summary: dict[str, Any] = {
            "memory_bundle_class": MemoryBundle.__name__,
            "memory_root_exists": rt.memory_root.exists(),
            "storage_db_exists": rt.storage_path.exists(),
            "storage_db_bytes": rt.storage_path.stat().st_size if rt.storage_path.exists() else 0,
        }
        diag = _collect_diagnostics(rt)

        summary = AuditExecutionSummary(
            provider_mode=resolved_mode,
            model=model,
            session_id=str(t1.session_id or active_agent.session_id),
            turn1_run_id=t1.run_id,
            turn1_state=t1.run_state,
            turn1_text=t1.text,
            turn1_stats=dict(t1.stats or {}),
            turn2_run_id=t2_id,
            turn2_state=t2_state,
            turn2_text=t2_text,
            turn2_stats=t2_stats,
            approvals=approvals,
            memory_bundle_summary=mem_summary,
            diagnostics_summary={
                "runtime_posture_keys": list(diag.get("runtime_posture", {}).keys())
                if isinstance(diag.get("runtime_posture"), dict)
                else [],
                "capability_keys": list(diag.get("capability_report", {}).keys())
                if isinstance(diag.get("capability_report"), dict)
                else [],
                "tool_inventory_type": type(diag.get("tool_inventory_report")).__name__,
            },
            output_dir=str(out_dir),
        )

        # Persist machine-readable run trace for reproducibility
        trace_path = out_dir / "latest_run_trace.json"
        trace_path.write_text(
            json.dumps(
                {
                    "provider_mode": summary.provider_mode,
                    "model": summary.model,
                    "session_id": summary.session_id,
                    "turn1_run_id": summary.turn1_run_id,
                    "turn1_state": summary.turn1_state,
                    "turn1_stats": summary.turn1_stats,
                    "turn2_run_id": summary.turn2_run_id,
                    "turn2_state": summary.turn2_state,
                    "turn2_stats": summary.turn2_stats,
                    "approvals": [
                        {
                            "tool_name": a.tool_name,
                            "approved": a.approved,
                            "reason": a.reason,
                        }
                        for a in summary.approvals
                    ],
                    "memory_bundle_summary": summary.memory_bundle_summary,
                    "diagnostics_summary": summary.diagnostics_summary,
                },
                indent=2,
            ),
            encoding="utf-8",
        )
        return summary
    finally:
        rt.close()
        if proxy_srv is not None:
            proxy_srv.shutdown()

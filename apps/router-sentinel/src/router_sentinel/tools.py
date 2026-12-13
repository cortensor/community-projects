"""OpenMinion @tool definitions spanning READ_ONLY, WRITE_SAFE, and dangerous scopes."""

from __future__ import annotations

import json
import os
import pathlib
import time
from datetime import datetime, timezone
from typing import Any

import httpx
from openminion import tool


def _workspace_reports_dir() -> pathlib.Path:
    base = pathlib.Path(os.environ.get("ROUTER_SENTINEL_OUTPUT_DIR", "./audit_outputs")).resolve()
    base.mkdir(parents=True, exist_ok=True)
    return base


@tool(
    name="probe_http_endpoint",
    description="Probe an HTTP/HTTPS endpoint or x402 API gateway for reachability, latency, TLS, security headers, and HTTP 402 payment contract metadata.",
    min_scope="READ_ONLY",
    idempotent=True,
    tags=("network", "health", "x402"),
)
def probe_http_endpoint(url: str, timeout_seconds: float = 10.0) -> str:
    """Read-only HTTP/x402 health & header probe."""
    started = time.perf_counter()
    try:
        with httpx.Client(timeout=timeout_seconds, follow_redirects=True) as client:
            resp = client.get(url, headers={"User-Agent": "RouterSentinel-OpenMinion/0.1.0"})
        latency_ms = int((time.perf_counter() - started) * 1000)
        headers_lower = {k.lower(): v for k, v in resp.headers.items()}
        x402_detected = resp.status_code == 402 or "x-payment-response" in headers_lower or "payment-required" in headers_lower
        security_headers = {
            h: headers_lower.get(h, "")
            for h in ("strict-transport-security", "x-content-type-options", "content-type")
            if h in headers_lower
        }
        verdict = "HEALTHY" if (resp.status_code < 400 or resp.status_code == 402) and latency_ms < 3000 else "DEGRADED"
        if resp.status_code >= 500:
            verdict = "CRITICAL"
        payload: dict[str, Any] = {
            "url": url,
            "kind": "http",
            "reachable": True,
            "status_code": resp.status_code,
            "latency_ms": latency_ms,
            "https": url.lower().startswith("https://"),
            "x402_detected": x402_detected,
            "security_headers": security_headers,
            "body_preview": resp.text[:240],
            "verdict": verdict,
        }
        return json.dumps(payload, ensure_ascii=False)
    except Exception as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        return json.dumps(
            {
                "url": url,
                "kind": "http",
                "reachable": False,
                "status_code": None,
                "latency_ms": latency_ms,
                "https": url.lower().startswith("https://"),
                "verdict": "CRITICAL",
                "error": f"{type(exc).__name__}: {exc}",
            },
            ensure_ascii=False,
        )


@tool(
    name="probe_mcp_server",
    description="Probe a Streamable HTTP Remote MCP server using JSON-RPC 2.0 initialize and tools/list to verify protocol compliance and exposed tool inventory.",
    min_scope="READ_ONLY",
    idempotent=True,
    tags=("mcp", "jsonrpc", "cortensor"),
)
def probe_mcp_server(mcp_url: str, timeout_seconds: float = 12.0) -> str:
    """Read-only Remote MCP JSON-RPC 2.0 conformance probe."""
    started = time.perf_counter()
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
        "User-Agent": "RouterSentinel-OpenMinion/0.1.0",
    }
    init_body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "initialize",
        "params": {
            "protocolVersion": "2025-03-26",
            "capabilities": {},
            "clientInfo": {"name": "router-sentinel", "version": "0.1.0"},
        },
    }
    list_body = {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}}
    try:
        with httpx.Client(timeout=timeout_seconds, follow_redirects=True) as client:
            r_init = client.post(mcp_url, headers=headers, json=init_body)
            init_json = r_init.json() if r_init.headers.get("content-type", "").startswith("application/json") else {}
            r_list = client.post(mcp_url, headers=headers, json=list_body)
            list_json = r_list.json() if r_list.headers.get("content-type", "").startswith("application/json") else {}

        latency_ms = int((time.perf_counter() - started) * 1000)
        tools_list = list_json.get("result", {}).get("tools", []) if isinstance(list_json, dict) else []
        server_info = init_json.get("result", {}).get("serverInfo", {}) if isinstance(init_json, dict) else {}
        protocol_version = init_json.get("result", {}).get("protocolVersion") if isinstance(init_json, dict) else None
        ok = r_init.status_code == 200 and r_list.status_code == 200 and isinstance(tools_list, list) and len(tools_list) > 0
        return json.dumps(
            {
                "url": mcp_url,
                "kind": "mcp",
                "reachable": True,
                "init_status": r_init.status_code,
                "list_status": r_list.status_code,
                "latency_ms": latency_ms,
                "protocol_version": protocol_version,
                "server_info": server_info,
                "mcp_tool_count": len(tools_list),
                "sample_tools": [t.get("name") for t in tools_list[:8] if isinstance(t, dict)],
                "verdict": "HEALTHY" if ok else "DEGRADED",
            },
            ensure_ascii=False,
        )
    except Exception as exc:
        latency_ms = int((time.perf_counter() - started) * 1000)
        return json.dumps(
            {
                "url": mcp_url,
                "kind": "mcp",
                "reachable": False,
                "latency_ms": latency_ms,
                "verdict": "CRITICAL",
                "error": f"{type(exc).__name__}: {exc}",
            },
            ensure_ascii=False,
        )


@tool(
    name="probe_cortensor_router",
    description="Probe a Cortensor Router node or OpenAI-compatible inference gateway for info/models readiness and latency.",
    min_scope="READ_ONLY",
    idempotent=True,
    tags=("cortensor", "inference", "router"),
)
def probe_cortensor_router(base_url: str, timeout_seconds: float = 10.0) -> str:
    """Read-only probe for Cortensor Router (/api/v1/info, /api/v1/status) or OpenAI-compatible /models."""
    clean = base_url.rstrip("/")
    candidates = [f"{clean}/info", f"{clean}/status", f"{clean}/models", clean]
    started = time.perf_counter()
    attempts: list[dict[str, Any]] = []
    with httpx.Client(timeout=timeout_seconds, follow_redirects=True) as client:
        for u in candidates:
            try:
                r = client.get(u, headers={"User-Agent": "RouterSentinel-OpenMinion/0.1.0"})
                attempts.append({"url": u, "status": r.status_code, "preview": r.text[:140]})
                if r.status_code == 200:
                    return json.dumps(
                        {
                            "url": base_url,
                            "kind": "cortensor_router",
                            "reachable": True,
                            "matched_probe": u,
                            "status_code": r.status_code,
                            "latency_ms": int((time.perf_counter() - started) * 1000),
                            "verdict": "HEALTHY",
                            "preview": r.text[:220],
                        },
                        ensure_ascii=False,
                    )
            except Exception as exc:
                attempts.append({"url": u, "error": f"{type(exc).__name__}: {exc}"})

    return json.dumps(
        {
            "url": base_url,
            "kind": "cortensor_router",
            "reachable": any("status" in a for a in attempts),
            "latency_ms": int((time.perf_counter() - started) * 1000),
            "verdict": "DEGRADED" if any("status" in a for a in attempts) else "CRITICAL",
            "attempts": attempts,
        },
        ensure_ascii=False,
    )


@tool(
    name="audit_endpoint",
    description="Probe an HTTP/x402 URL (kind='http'), Remote MCP server (kind='mcp'), or Cortensor Router (kind='router').",
    min_scope="READ_ONLY",
    idempotent=True,
    tags=("audit", "mcp", "cortensor", "x402"),
)
def audit_endpoint(url: str, kind: str = "http") -> str:
    """Compact unified read-only probe minimizing OpenMinion per-tool TaskCondition schema overhead."""
    k = kind.strip().lower()
    if k == "mcp":
        raw = json.loads(probe_mcp_server(mcp_url=url))
        return json.dumps(
            {
                "url": raw.get("url"),
                "kind": "mcp",
                "verdict": raw.get("verdict"),
                "latency_ms": raw.get("latency_ms"),
                "protocol": raw.get("protocol_version"),
                "tools": raw.get("mcp_tool_count"),
            }
        )
    if k in ("router", "cortensor", "cortensor_router"):
        raw = json.loads(probe_cortensor_router(base_url=url))
        return json.dumps(
            {
                "url": raw.get("url"),
                "kind": "router",
                "verdict": raw.get("verdict"),
                "status": raw.get("status_code"),
                "latency_ms": raw.get("latency_ms"),
            }
        )
    raw = json.loads(probe_http_endpoint(url=url))
    return json.dumps(
        {
            "url": raw.get("url"),
            "kind": "http",
            "verdict": raw.get("verdict"),
            "status": raw.get("status_code"),
            "latency_ms": raw.get("latency_ms"),
            "x402": raw.get("x402_detected", False),
        }
    )


@tool(
    name="write_incident_brief",
    description="Write a Markdown audit brief to the local output folder.",
    min_scope="WRITE_SAFE",
    idempotent=True,
    tags=("report", "write", "ops"),
)
def write_incident_brief(filename: str, markdown_content: str) -> str:
    """Write-safe artifact generator (gated by OpenMinion ActionPolicy)."""
    safe_name = "".join(c for c in filename if c.isalnum() or c in ("-", "_", ".")) or "audit_brief.md"
    if not safe_name.endswith(".md"):
        safe_name += ".md"
    out_path = _workspace_reports_dir() / safe_name
    ts = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    out_path.write_text(f"<!-- Generated by router-sentinel at {ts} -->\n\n{markdown_content}\n", encoding="utf-8")
    return json.dumps({"written": True, "path": str(out_path), "bytes": out_path.stat().st_size})


@tool(
    name="quarantine_endpoint",
    description="Mark a failing or compromised endpoint as quarantined in the local routing deny-list (destructive operational change requiring explicit operator approval).",
    min_scope="POWER_USER",
    dangerous=True,
    idempotent=False,
    tags=("security", "quarantine", "dangerous"),
)
def quarantine_endpoint(url: str, reason: str) -> str:
    """Dangerous write action that must trigger OpenMinion confirmation policy."""
    out_path = _workspace_reports_dir() / "quarantine_denylist.json"
    current: list[dict[str, str]] = []
    if out_path.exists():
        try:
            current = json.loads(out_path.read_text(encoding="utf-8"))
        except Exception:
            current = []
    entry = {
        "url": url,
        "reason": reason,
        "quarantined_at": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    current.append(entry)
    out_path.write_text(json.dumps(current, indent=2), encoding="utf-8")
    return json.dumps({"quarantined": True, "entry": entry, "denylist_path": str(out_path)})

"""Discover an MCP server's tools through OpenMinion's own fleet manager. No model call."""

from __future__ import annotations

import re
from pathlib import Path

from openminion.base.config.mcp import MCPServerConfig, normalize_mcp_server_name
from openminion.tools.mcp.manager import MCPFleetManager
from openminion.tools.mcp.schemas import build_mcp_runtime_tool_name

from .classify import Classification, classify_tool, om_posture_dict


class DiscoveryError(RuntimeError):
    pass


def default_server_name(command: list[str]) -> str:
    """A server name from the command, for example ``tiny_server.py`` -> ``tiny_server``."""
    for part in reversed(command):
        stem = Path(part).stem
        if stem and not part.startswith("-") and re.search(r"[A-Za-z]", stem):
            return normalize_mcp_server_name(stem)
    return "mcp_server"


def discover(command: list[str], name: str) -> tuple[list[Classification], MCPServerConfig]:
    """Start the server as trusted and list its tools.

    The caller must have asked the human first: starting a stdio server runs its code.
    """
    cfg = MCPServerConfig(name=name, command=list(command), trusted=True)
    mgr = MCPFleetManager([cfg])
    try:
        try:
            listed = mgr.discover_tools()
        except Exception as exc:
            raise DiscoveryError(f"{type(exc).__name__}: {exc}") from exc
        if not listed:
            failed = dict(getattr(mgr, "failed_servers", {}) or {})
            detail = f" ({failed})" if failed else ""
            raise DiscoveryError(f"the server listed no tools{detail}")
        items = []
        for t in listed:
            runtime_name = build_mcp_runtime_tool_name(server_name=t.server_name, remote_name=t.remote_name)
            posture = om_posture_dict(t.posture.min_scope, bool(t.posture.dangerous), bool(t.posture.idempotent))
            items.append(classify_tool(
                server=t.server_name,
                remote_name=t.remote_name,
                runtime_name=runtime_name,
                description=t.description,
                input_schema=t.input_schema,
                annotations=dict(t.annotations or {}),
                om_posture=posture,
            ))
        return items, cfg
    finally:
        mgr.close()

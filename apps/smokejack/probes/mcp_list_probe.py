"""List a stdio MCP server's tools + OpenMinion posture/risk via SDK internals (no model call)."""
import sys
from pathlib import Path

from openminion.base.config.mcp import MCPServerConfig, MCPApprovalConfig
from openminion.tools.mcp.manager import MCPFleetManager
from openminion.tools.mcp.plugin import _mcp_tool_risk, _mcp_approval_required
from openminion.tools.mcp.schemas import build_mcp_runtime_tool_name

srv = str(Path(__file__).resolve().parent.parent / "fixtures" / "mcp" / "tiny_server.py")
for trusted in (False, True):
    cfg = MCPServerConfig(name="tiny", command=[sys.executable, srv], trusted=trusted,
                          approval=MCPApprovalConfig(mode="dangerous"))
    mgr = MCPFleetManager([cfg])
    try:
        try:
            tools = mgr.discover_tools()
        except Exception as exc:  # untrusted stdio servers refuse to start
            print(f"trusted={trusted} RAISED {type(exc).__name__}: {exc}")
            continue
        print(f"trusted={trusted} failed={dict(mgr.failed_servers)}")
        for t in tools:
            rt_name = build_mcp_runtime_tool_name(server_name=t.server_name, remote_name=t.remote_name)
            print(f"  {rt_name:22} {t.posture} risk={_mcp_tool_risk(t)} "
                  f"approval(dangerous)={_mcp_approval_required(approval=cfg.approval, tool=t, runtime_tool_name=rt_name)}")
    finally:
        mgr.close()

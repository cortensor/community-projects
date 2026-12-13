"""Integration tests verifying OpenMinion 0.1.26 Agent, Handoff, ActionPolicy, Sessions & Diagnostics."""

from __future__ import annotations

import json
import os
import pathlib
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from openminion import APIRuntime, Agent, Handoff, subagent

from router_sentinel.configs import build_openminion_config
from router_sentinel.runner import run_endpoint_audit, run_runtime_diagnostics
from router_sentinel.tools import (
    probe_cortensor_router,
    probe_http_endpoint,
    probe_mcp_server,
    quarantine_endpoint,
    write_incident_brief,
)


def _start_scripted_openai_server(tool_call_script: list[dict] | None = None):
    state = {"calls": 0, "tool_executed": False}
    script = list(tool_call_script or [])

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", 0))
            req = json.loads(self.rfile.read(length).decode())
            state["calls"] += 1
            tools = req.get("tools") or []
            tool_names = [t.get("function", {}).get("name") for t in tools]

            # Respond to internal submit_output structured calls cleanly
            if tool_names == ["submit_output"]:
                msg = {"role": "assistant", "content": '{"freshness_sensitive": false, "needs_live_data": false}'}
            elif script and any(item["name"] in tool_names for item in script):
                next_call = script.pop(0)
                msg = {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": f"call_{state['calls']}",
                            "type": "function",
                            "function": {
                                "name": next_call["name"],
                                "arguments": json.dumps(next_call["arguments"]),
                            },
                        }
                    ],
                }
            else:
                msg = {
                    "role": "assistant",
                    "content": "Audit complete. All requested targets verified and documented.",
                }

            body = json.dumps(
                {
                    "id": f"mock_{state['calls']}",
                    "object": "chat.completion",
                    "model": "mock-cortensor",
                    "choices": [{"index": 0, "message": msg, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 120, "completion_tokens": 24},
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    srv = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}", state


def test_runtime_diagnostics_reports_posture_and_agents(tmp_path: pathlib.Path):
    diag = run_runtime_diagnostics(workspace_dir=tmp_path / "ws", provider_mode="echo")
    assert diag["provider_mode"] == "echo"
    assert "runtime_posture" in diag
    assert "capability_report" in diag
    assert "tool_inventory_report" in diag
    assert "coordinator" in diag["registered_agents"]


def test_handoff_and_subagent_lineage(tmp_path: pathlib.Path):
    cfg, _, _ = build_openminion_config("echo")
    rt = APIRuntime.from_config(config=cfg, home_root=tmp_path / "h", data_root=tmp_path / "d")
    try:
        parent = Agent(
            name="parent-coord",
            agent_id="coordinator",
            instructions="Coordinate audits.",
            runtime=rt,
            tools=[probe_http_endpoint],
        )
        child = subagent(
            parent,
            name="specialist",
            instructions="Verify MCP servers.",
            tools=[probe_mcp_server, probe_cortensor_router],
            timeout_seconds=30,
        )
        coord = Agent(
            name="parent-coord",
            agent_id="coordinator",
            instructions="Coordinate audits.",
            runtime=rt,
            tools=[probe_http_endpoint],
            handoffs=[Handoff(target=child, name="delegate_mcp", description="Delegate MCP checks")],
        )
        assert "delegate_mcp" in coord.handoff_tool_names
        assert child.subagent_context is not None
        assert child.subagent_context.timeout_seconds == 30
    finally:
        rt.close()


def test_action_policy_blocks_dangerous_quarantine_when_denied(tmp_path: pathlib.Path):
    os.environ["ROUTER_SENTINEL_OUTPUT_DIR"] = str(tmp_path / "out")
    srv, base, _ = _start_scripted_openai_server(
        [
            {
                "name": "quarantine_endpoint",
                "arguments": {"url": "https://unhealthy.example", "reason": "503 spike"},
            }
        ]
    )
    try:
        cfg, _, _ = build_openminion_config("pollinations", base_url_override=base)
        rt = APIRuntime.from_config(config=cfg, home_root=tmp_path / "h", data_root=tmp_path / "d")
        approval_calls: list[str] = []
        try:
            def deny_all(tool_name, args, reason):
                approval_calls.append(tool_name)
                return False

            with Agent(
                name="policy-test",
                agent_id="coordinator",
                instructions="Audit target.",
                runtime=rt,
                tools=[quarantine_endpoint],
            ) as agent:
                agent.run("Quarantine https://unhealthy.example", approval_callback=deny_all)

            assert "quarantine_endpoint" in approval_calls
            assert not (tmp_path / "out" / "quarantine_denylist.json").exists()
        finally:
            rt.close()
    finally:
        srv.shutdown()


def test_multiturn_durable_session_with_write_approval(tmp_path: pathlib.Path):
    srv, base, _ = _start_scripted_openai_server(
        [
            {
                "name": "write_incident_brief",
                "arguments": {
                    "filename": "latest_audit_brief.md",
                    "markdown_content": "# Audit\nVerified healthy.",
                },
            }
        ]
    )
    try:
        cfg, _, _ = build_openminion_config("pollinations", base_url_override=base)
        out_dir = tmp_path / "out"
        os.environ["ROUTER_SENTINEL_OUTPUT_DIR"] = str(out_dir)
        rt = APIRuntime.from_config(config=cfg, home_root=tmp_path / "h", data_root=tmp_path / "d")
        approved_tools: list[str] = []
        try:
            def approve_writes(tool_name, args, reason):
                approved_tools.append(tool_name)
                return tool_name == "write_incident_brief"

            with Agent(
                name="session-test",
                agent_id="coordinator",
                instructions="Write brief then summarize.",
                runtime=rt,
                tools=[write_incident_brief],
            ) as agent:
                r1 = agent.run("Write the audit brief.", approval_callback=approve_writes)
                r2 = agent.run("Resume and confirm completion.", session_id=r1.session_id, resume=True)

            assert r1.session_id == r2.session_id
            assert r1.run_state == "completed"
            assert r2.run_state == "completed"
            assert rt.storage_path.exists() and rt.storage_path.stat().st_size > 0
            assert "write_incident_brief" in approved_tools
            assert (out_dir / "latest_audit_brief.md").exists()
        finally:
            rt.close()
    finally:
        srv.shutdown()

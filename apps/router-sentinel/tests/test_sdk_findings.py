"""Executable reproductions of concrete OpenMinion 0.1.26 SDK findings documented in BUILDING_BLOCKS_TESTED.md."""

from __future__ import annotations

import json
import pathlib
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest
from openminion import APIRuntime, Agent, OpenMinionConfig, tool
from openminion.base.config.base import ConfigError
from openminion.base.config.core import ConfigValidationError
from openminion.base.config.io import load_config

from router_sentinel.configs import build_openminion_config
from router_sentinel.tools import (
    probe_cortensor_router,
    probe_http_endpoint,
    probe_mcp_server,
    quarantine_endpoint,
    write_incident_brief,
)


def test_finding_1_yaml_config_rejected_by_load_config(tmp_path: pathlib.Path):
    """Finding 1: load_config() calls json.loads() even on .yaml files despite pyyaml being a core dependency."""
    yaml_cfg = tmp_path / "openminion.yaml"
    yaml_cfg.write_text("default_agent: coordinator\nagents:\n  coordinator:\n    provider: echo\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="Invalid JSON config"):
        load_config(yaml_cfg)


def test_finding_2_default_openminion_config_fails_bootstrap(tmp_path: pathlib.Path):
    """Finding 2: OpenMinionConfig() default constructor produces empty agents dict and fails APIRuntime.from_config()."""
    cfg = OpenMinionConfig()
    with pytest.raises(ConfigValidationError, match="OpenMinionConfig.agents is empty"):
        APIRuntime.from_config(config=cfg, home_root=tmp_path / "h", data_root=tmp_path / "d")


def test_finding_3_unvalidated_min_scope_lowercase_read():
    """Finding 3: @tool(min_scope='read') does not validate scope spelling at decoration time."""
    @tool(name="demo_lowercase_scope", description="Demo", min_scope="read", idempotent=True)
    def demo_fn(x: str) -> str:
        return x

    # Accepted silently instead of raising ValueError for non-canonical scope (canonical is 'READ_ONLY')
    assert demo_fn.tool_decl.min_scope == "read"


def test_finding_4_task_update_schema_duplicated_per_tool(tmp_path: pathlib.Path):
    """Finding 4: OpenMinion duplicates ~1.6KB task_update + $defs.TaskCondition schema onto EVERY tool."""
    captured: list[dict] = []

    class CaptureHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            n = int(self.headers.get("Content-Length", 0))
            captured.append(json.loads(self.rfile.read(n).decode()))
            body = json.dumps(
                {
                    "id": "cap1",
                    "object": "chat.completion",
                    "model": "mock",
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": "OK"}, "finish_reason": "stop"}],
                }
            ).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass

    srv = HTTPServer(("127.0.0.1", 0), CaptureHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        cfg, _, _ = build_openminion_config("pollinations", base_url_override=f"http://127.0.0.1:{srv.server_address[1]}")
        rt = APIRuntime.from_config(config=cfg, home_root=tmp_path / "h", data_root=tmp_path / "d")
        try:
            with Agent(
                name="measure-5",
                agent_id="coordinator",
                instructions="Be brief.",
                runtime=rt,
                tools=[
                    probe_http_endpoint,
                    probe_mcp_server,
                    probe_cortensor_router,
                    write_incident_brief,
                    quarantine_endpoint,
                ],
            ) as agent:
                agent.run("Ping")
        finally:
            rt.close()
    finally:
        srv.shutdown()

    # Find the main tool-bearing request
    tool_reqs = [c for c in captured if len(c.get("tools") or []) == 5]
    assert len(tool_reqs) >= 1
    tools_payload = tool_reqs[0]["tools"]
    # Every single tool contains a duplicated TaskCondition definition
    task_cond_copies = sum(
        1 for t in tools_payload if "TaskCondition" in (t.get("function", {}).get("parameters", {}).get("$defs") or {})
    )
    assert task_cond_copies == 5
    assert len(json.dumps(tool_reqs[0])) > 18000

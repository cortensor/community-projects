"""Offline + loopback E2E pytest suite for mcp-policy-sentinel on openminion==0.1.25."""

from __future__ import annotations

import json
import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from openminion import MemoryBundle

from mcp_policy_sentinel.agent import (
    ApprovalEvent,
    export_audit_memory_bundle,
    make_policy_approval_callback,
    run_sentinel_workflow,
)
from mcp_policy_sentinel.runtime import collect_runtime_diagnostics, create_runtime
from mcp_policy_sentinel.scanner import build_hardened_config, compute_hardened_diff, scan_config_file

SAMPLE_CFG = Path(__file__).resolve().parent.parent / "samples" / "vulnerable-mcp.json"


def test_static_scanner_detects_secrets_root_mount_and_bloat():
    report = scan_config_file(SAMPLE_CFG)
    assert report["server_count"] == 6
    assert report["high_severity_count"] >= 4
    assert report["total_estimated_schema_tokens"] > 20_000
    categories = {f["category"] for f in report["findings"]}
    assert "database_credential_uri" in categories
    assert "root_filesystem_mount" in categories
    assert "context_window_bloat" in categories


def test_hardened_config_strips_secrets_and_root_mount():
    raw = json.loads(SAMPLE_CFG.read_text(encoding="utf-8"))
    hardened = build_hardened_config(raw, max_servers=3)
    serialized = json.dumps(hardened)
    assert "DemoPassword99" not in serialized
    assert "demo_hardcoded_pat" not in serialized
    assert '"/"' not in serialized
    assert len(hardened["mcpServers"]) == 3


def test_compute_hardened_diff_reduces_tokens_and_high_findings():
    diff = compute_hardened_diff(SAMPLE_CFG, max_servers=3)
    assert diff["tokens_saved"] > 10_000
    assert diff["after_high_findings"] == 0
    assert "--- a/vulnerable-mcp.json" in diff["unified_diff"]


def test_approval_callback_gates_mutating_writes():
    events: list[ApprovalEvent] = []
    deny_cb = make_policy_approval_callback(approve_writes=False, audit_log=events)
    assert deny_cb("scan_mcp_config", {}, None, None) is True
    assert deny_cb("diff_hardened_config", {}, None, None) is True
    assert deny_cb("write_hardened_config", {}, None, None) is False
    assert deny_cb("exec_shell", {}, None, None) is False
    assert events[2].reason == "denied_by_default_guardrail"

    allow_events: list[ApprovalEvent] = []
    allow_cb = make_policy_approval_callback(approve_writes=True, audit_log=allow_events)
    assert allow_cb("write_hardened_config", {}, None, None) is True
    assert allow_events[0].reason == "operator_approved_write"


def test_memory_bundle_roundtrip():
    report = scan_config_file(SAMPLE_CFG)
    diff = compute_hardened_diff(SAMPLE_CFG)
    bundle = export_audit_memory_bundle(report, diff)
    restored = MemoryBundle.from_json(bundle.to_json())
    assert restored.version == "memory_bundle.v1"
    assert len(restored.items) == 1
    assert restored.items[0]["tokens_saved"] == diff["tokens_saved"]


def test_openminion_runtime_boot_and_diagnostics(tmp_path: Path):
    os.environ.setdefault("OPENAI_API_KEY", "test-dummy-key")
    rt = create_runtime(tmp_path / "om-home", base_url="http://127.0.0.1:9/v1")
    try:
        diag = collect_runtime_diagnostics(rt, tmp_path / "om-home")
        assert "sentinel" in diag["registered_agents"]
        assert "patch_architect" in diag["registered_agents"]
        assert len(diag["capability_report_keys"]) > 0
    finally:
        rt.close()


def test_end_to_end_loopback_workflow_with_openminion(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    """Run full 2-turn OpenMinion Agent.run workflow against a deterministic local OpenAI server."""
    call_counter = {"n": 0}

    class MockOpenAIHandler(BaseHTTPRequestHandler):
        def do_POST(self):
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            call_counter["n"] += 1
            payload = {
                "id": f"chatcmpl-mock-{call_counter['n']}",
                "object": "chat.completion",
                "created": 1796840000,
                "model": "mock-llama",
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": f"Verified audit step {call_counter['n']}: detected hardcoded credentials, root '/' mount, and >20k token bloat.",
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {"prompt_tokens": 120, "completion_tokens": 24, "total_tokens": 144},
            }
            raw = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)

        def log_message(self, format, *args):
            return

    server = HTTPServer(("127.0.0.1", 0), MockOpenAIHandler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        monkeypatch.setenv("OPENAI_API_KEY", "mock-local-key")
        out_file = tmp_path / "hardened.json"
        res = run_sentinel_workflow(
            SAMPLE_CFG,
            home_root=tmp_path / "om-home",
            apply_output=out_file,
            approve_writes=False,
            model="mock-llama",
            base_url=f"http://127.0.0.1:{port}/v1",
        )
        assert res["turn1"]["run_state"] == "completed"
        assert res["turn2"]["run_state"] == "completed"
        assert res["output_written"] is False
        assert res["memory_bundle"]["items_count"] == 1
        assert call_counter["n"] >= 2
    finally:
        server.shutdown()
        server.server_close()

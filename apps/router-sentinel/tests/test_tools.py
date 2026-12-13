"""Unit tests for Router Sentinel @tool declarations and behavior."""

from __future__ import annotations

import json
import os
import pathlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import threading

from router_sentinel.tools import (
    audit_endpoint,
    probe_cortensor_router,
    probe_http_endpoint,
    probe_mcp_server,
    quarantine_endpoint,
    write_incident_brief,
)


class _LocalTestHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path == "/health":
            body = json.dumps({"status": "ok"}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/paid":
            body = json.dumps({"error": "payment_required"}).encode()
            self.send_response(402)
            self.send_header("Content-Type", "application/json")
            self.send_header("PAYMENT-REQUIRED", "x402-base-usdc")
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/info":
            body = json.dumps({"router": "cortensor-testnet", "ready": True}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()

    def do_POST(self):
        length = int(self.headers.get("Content-Length", 0))
        req = json.loads(self.rfile.read(length).decode())
        method = req.get("method")
        if method == "initialize":
            resp = {
                "jsonrpc": "2.0",
                "id": req.get("id", 1),
                "result": {
                    "protocolVersion": "2025-03-26",
                    "serverInfo": {"name": "mock-mcp", "version": "1.0.0"},
                },
            }
        else:
            resp = {
                "jsonrpc": "2.0",
                "id": req.get("id", 2),
                "result": {
                    "tools": [
                        {"name": "tool_a", "description": "A"},
                        {"name": "tool_b", "description": "B"},
                    ]
                },
            }
        body = json.dumps(resp).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def _start_server():
    srv = HTTPServer(("127.0.0.1", 0), _LocalTestHandler)
    t = threading.Thread(target=srv.serve_forever, daemon=True)
    t.start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def test_tool_scopes_and_metadata():
    assert probe_http_endpoint.tool_decl.min_scope == "READ_ONLY"
    assert probe_mcp_server.tool_decl.min_scope == "READ_ONLY"
    assert probe_cortensor_router.tool_decl.min_scope == "READ_ONLY"
    assert audit_endpoint.tool_decl.min_scope == "READ_ONLY"
    assert write_incident_brief.tool_decl.min_scope == "WRITE_SAFE"
    assert quarantine_endpoint.tool_decl.min_scope == "POWER_USER"
    assert quarantine_endpoint.tool_decl.dangerous is True


def test_http_x402_mcp_and_router_probes():
    srv, base = _start_server()
    try:
        health = json.loads(probe_http_endpoint(f"{base}/health"))
        assert health["reachable"] is True
        assert health["status_code"] == 200
        assert health["verdict"] == "HEALTHY"

        paid = json.loads(probe_http_endpoint(f"{base}/paid"))
        assert paid["status_code"] == 402
        assert paid["x402_detected"] is True

        mcp = json.loads(probe_mcp_server(f"{base}/mcp"))
        assert mcp["verdict"] == "HEALTHY"
        assert mcp["mcp_tool_count"] == 2
        assert mcp["protocol_version"] == "2025-03-26"

        router = json.loads(probe_cortensor_router(base))
        assert router["verdict"] == "HEALTHY"
        assert router["matched_probe"].endswith("/info")

        unified = json.loads(audit_endpoint(f"{base}/mcp", kind="mcp"))
        assert unified["tools"] == 2
    finally:
        srv.shutdown()


def test_write_and_quarantine_artifacts(tmp_path: pathlib.Path):
    os.environ["ROUTER_SENTINEL_OUTPUT_DIR"] = str(tmp_path)
    brief = json.loads(write_incident_brief("test_brief.md", "# Report\nAll healthy."))
    assert brief["written"] is True
    assert (tmp_path / "test_brief.md").exists()

    q = json.loads(quarantine_endpoint("https://bad.example", "HTTP 503 outage"))
    assert q["quarantined"] is True
    data = json.loads((tmp_path / "quarantine_denylist.json").read_text(encoding="utf-8"))
    assert len(data) == 1
    assert data[0]["url"] == "https://bad.example"

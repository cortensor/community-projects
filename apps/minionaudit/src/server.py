"""Zero-dependency HTTP REST, MCP JSON-RPC 2.0, and A2A server for MinionAudit."""

from __future__ import annotations

import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from src.cortensor_router import simulate_cortensor_session
from src.openminion_sdk_bridge import get_sdk_status
from src.openminion_trace import (
    TRACE_PRESETS,
    audit_openminion_trace,
    get_trace_preset,
    handle_mcp_request,
    parse_trace_payload,
)

ROOT_DIR = Path(__file__).resolve().parent.parent
WEB_DIR = ROOT_DIR / "web"
FEEDBACK_PATH = ROOT_DIR / "OPENMINION_FEEDBACK.md"


class MinionAuditHandler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
        return

    def _send_json(self, code: int, payload: Any) -> None:
        raw = json.dumps(payload).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(raw)

    def _send_text(self, code: int, text: str, content_type: str) -> None:
        raw = text.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(raw)

    def do_OPTIONS(self) -> None:  # noqa: N802
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def do_GET(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)

        if path == "/api/health":
            self._send_json(200, {"status": "ok", "service": "minionaudit-cortensor", "openminion_target": "0.1.x"})
            return

        if path == "/api/presets":
            self._send_json(200, {"presets": list(TRACE_PRESETS.keys())})
            return

        if path == "/api/sdk-status":
            self._send_json(200, get_sdk_status())
            return

        if path == "/api/audit-trace":
            preset = qs.get("preset", ["safe_eval"])[0]
            thresh = float(qs.get("threshold", ["0.65"])[0])
            try:
                self._send_json(200, audit_openminion_trace(get_trace_preset(preset), similarity_threshold=thresh))
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})
            return

        if path == "/api/verify-poi":
            miners = int(qs.get("miners", ["5"])[0])
            byz = int(qs.get("byzantine_pct", ["20"])[0])
            thresh = float(qs.get("threshold", ["0.65"])[0])
            try:
                self._send_json(200, simulate_cortensor_session(miner_count=miners, byzantine_rate_pct=byz, similarity_threshold=thresh))
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})
            return

        if path == "/api/feedback.md":
            txt = FEEDBACK_PATH.read_text(encoding="utf-8") if FEEDBACK_PATH.exists() else ""
            self._send_text(200, txt, "text/markdown; charset=utf-8")
            return

        if path == "/.well-known/agent.json":
            self._send_json(
                200,
                {
                    "name": "MinionAudit",
                    "description": "OpenMinion 0.1 Execution Trace Guardrail & Cortensor Router PoI Consensus Auditor",
                    "version": "1.0.0",
                    "protocols": ["mcp-jsonrpc-2.0", "a2a-card"],
                    "mcp_endpoint": "/mcp",
                    "capabilities": ["audit_openminion_trace", "verify_cortensor_poi"],
                    "repository": "https://github.com/briantrivo/minionaudit-cortensor",
                },
            )
            return

        if path in ("/", "/index.html"):
            idx = WEB_DIR / "index.html"
            if idx.exists():
                self._send_text(200, idx.read_text(encoding="utf-8"), "text/html; charset=utf-8")
                return

        if path == "/icon.svg":
            svg = WEB_DIR / "icon.svg"
            if svg.exists():
                self._send_text(200, svg.read_text(encoding="utf-8"), "image/svg+xml; charset=utf-8")
                return

        self._send_json(404, {"error": f"Route not found: {path}"})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urlparse(self.path)
        length = int(self.headers.get("Content-Length", "0"))
        try:
            body = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception as exc:
            self._send_json(400, {"error": f"Invalid JSON: {exc}"})
            return

        if parsed.path == "/mcp":
            self._send_json(200, handle_mcp_request(body))
            return

        if parsed.path == "/api/audit-trace":
            try:
                trace = parse_trace_payload(body.get("trace", body))
                thresh = float(body.get("threshold", 0.65))
                self._send_json(200, audit_openminion_trace(trace, similarity_threshold=thresh))
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})
            return

        self._send_json(404, {"error": f"POST route not found: {parsed.path}"})


def run_server(port: int | None = None) -> None:
    bind_port = port or int(os.environ.get("PORT", "8840"))
    server = ThreadingHTTPServer(("127.0.0.1", bind_port), MinionAuditHandler)
    print(f"MinionAudit Studio serving at http://127.0.0.1:{bind_port}/", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    run_server()

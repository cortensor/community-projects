"""Offline proof that preset api_key_env is resolved and sent as Authorization header."""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from promise_ledger.runtime import open_runtime
from tests.fakes.fake_openai import text_completion


def test_gemini_preset_reads_api_key_from_env_through_agent_overrides(
    spaced_tmp_dir: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_auth: list[str] = []

    class _AuthCaptureHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
            return

        def do_POST(self) -> None:  # noqa: N802
            seen_auth.append(self.headers.get("Authorization", ""))
            length = int(self.headers.get("Content-Length", "0"))
            _ = self.rfile.read(length)
            out = json.dumps(text_completion("OK")).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)

    httpd = ThreadingHTTPServer(("127.0.0.1", 0), _AuthCaptureHandler)
    port = int(httpd.server_address[1])
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    try:
        expected_val = "pl-env-token-001"
        monkeypatch.setenv("GEMINI_API_KEY", expected_val)
        with open_runtime(
            "gemini",
            data_dir=spaced_tmp_dir / ".pl-data",
            memory_enabled=False,
            base_url_override=f"http://127.0.0.1:{port}/v1",
            api_key_override=None,
        ) as bundle:
            agent = bundle.build_agent(
                instructions="Reply OK.",
                session_id="pl:env-auth:1",
                tools=[],
            )
            agent.run("ping", session_id="pl:env-auth:1", timeout_seconds=30.0)
    finally:
        httpd.shutdown()
        httpd.server_close()

    assert seen_auth
    assert any(h == f"Bearer {expected_val}" for h in seen_auth)

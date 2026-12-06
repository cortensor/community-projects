"""Repro 2: CortensorProvider treats top-level 'message' on HTTP 200 choices as error and clamps max_tokens >= 4096."""

from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, HTTPServer
import threading

import openminion
from openminion.modules.llm.errors import LLMCtlError
from openminion.modules.llm.providers.cortensor.adapter import CortensorProvider
from openminion.modules.llm.schemas import LLMRequest, Message


def run_repro() -> None:
    print(f"openminion={openminion.__version__}")
    captured_bodies: list[dict] = []

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: object) -> None:
            return

        def do_POST(self) -> None:
            length = int(self.headers.get("Content-Length", "0"))
            raw = self.rfile.read(length)
            captured_bodies.append(json.loads(raw.decode("utf-8")))
            payload = {
                "id": "cmpl-test-1",
                "status": "ok",
                "message": "completed",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": "pong"},
                        "finish_reason": "stop",
                    }
                ],
            }
            body = json.dumps(payload).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = HTTPServer(("127.0.0.1", 0), Handler)
    port = server.server_address[1]
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    provider = CortensorProvider()
    try:
        req = LLMRequest(
            provider="cortensor",
            model="gpt-oss-20b",
            messages=[Message(role="user", content="ping")],
            max_output_tokens=256,
        )
        cfg = {
            "base_url": f"http://127.0.0.1:{port}/api/v2/completions",
            "api_mode": "cortensor_completion",
            "session_id": 1,
            "result_wait_attempts": 1,
            "empty_result_max_attempts": 1,
            "max_tokens": 512,
        }
        try:
            resp = provider.complete(req, cfg)
            print("2a UNEXPECTED OK:", resp.output_text)
        except LLMCtlError as exc:
            print(f"2a RAISED {type(exc).__name__}({exc.code!r}): {exc.message}")

        if captured_bodies:
            sent_max_tokens = captured_bodies[0].get("max_tokens")
            print(
                f"2b sent max_tokens={sent_max_tokens!r} (requested max_output_tokens=256, config max_tokens=512)"
            )
    finally:
        provider.close()
        server.shutdown()
        server.server_close()


if __name__ == "__main__":
    run_repro()

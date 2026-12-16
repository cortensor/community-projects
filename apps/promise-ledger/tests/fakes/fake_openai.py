"""Stdlib fake OpenAI server supporting record and deterministic sequence-replay modes."""

from __future__ import annotations

import json
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any


class FakeOpenAIServer:
    """Local OpenAI-compatible HTTP server for offline Agent tests."""

    def __init__(
        self,
        responses: list[dict[str, Any]] | None = None,
        responder: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    ) -> None:
        self._responses = list(responses or [])
        self._responder = responder
        self.requests: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        server_ref = self

        class _Handler(BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: Any) -> None:  # noqa: A002
                return

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length", "0"))
                raw_body = self.rfile.read(length).decode("utf-8")
                payload = json.loads(raw_body) if raw_body else {}
                # Never record Authorization headers
                with server_ref._lock:
                    server_ref.requests.append(payload)
                    if server_ref._responder is not None:
                        resp = server_ref._responder(payload)
                    elif server_ref._responses:
                        resp = server_ref._responses.pop(0)
                    else:
                        resp = text_completion("OK")
                out = json.dumps(resp).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(out)))
                self.end_headers()
                self.wfile.write(out)

        self._httpd = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
        self.port = int(self._httpd.server_address[1])
        self._thread = threading.Thread(target=self._httpd.serve_forever, daemon=True)
        self._thread.start()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}/v1"

    def close(self) -> None:
        self._httpd.shutdown()
        self._httpd.server_close()

    def __enter__(self) -> FakeOpenAIServer:
        return self

    def __exit__(self, *args: object) -> None:
        self.close()


def text_completion(content: str, *, comp_id: str = "cmpl-fake") -> dict[str, Any]:
    """Build a minimal valid OpenAI chat.completion text response."""
    return {
        "id": comp_id,
        "object": "chat.completion",
        "choices": [
            {
                "index": 0,
                "message": {"role": "assistant", "content": content},
                "finish_reason": "stop",
            }
        ],
        "usage": {"prompt_tokens": 120, "completion_tokens": 20, "total_tokens": 140},
    }


def tool_call_completion(
    tool_name: str,
    arguments: dict[str, Any],
    *,
    call_id: str = "call_1",
) -> dict[str, Any]:
    """Build a minimal valid OpenAI chat.completion tool_calls response."""
    return {
        "id": f"cmpl-{call_id}",
        "object": "chat.completion",
        "choices": [
            {
                "index": 0,
                "message": {
                    "role": "assistant",
                    "content": None,
                    "tool_calls": [
                        {
                            "id": call_id,
                            "type": "function",
                            "function": {
                                "name": tool_name,
                                "arguments": json.dumps(arguments),
                            },
                        }
                    ],
                },
                "finish_reason": "tool_calls",
            }
        ],
        "usage": {"prompt_tokens": 120, "completion_tokens": 25, "total_tokens": 145},
    }


def load_cassette(path: Path) -> list[dict[str, Any]]:
    """Load a sanitized sequence-replay cassette JSON file."""
    return list(json.loads(path.read_text(encoding="utf-8")))

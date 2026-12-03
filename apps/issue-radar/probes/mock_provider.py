"""A tiny OpenAI-compatible mock server for offline SDK probes.

It records every request body and returns scripted responses, so probes can
assert on the exact payload OpenMinion sends (tool list, system prompt, message
history) without spending a model call.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable


class MockProvider:
    def __init__(
        self,
        responses: list[dict[str, Any]] | None = None,
        responder: Callable[[dict[str, Any]], dict[str, Any]] | None = None,
    ) -> None:
        self.responses = list(responses or [])
        # Optional: decide the reply from the request itself, for flows that make
        # internal housekeeping calls before the one that matters.
        self.responder = responder
        self.requests: list[dict[str, Any]] = []
        self._server: ThreadingHTTPServer | None = None
        self._thread: threading.Thread | None = None

    # -- lifecycle -----------------------------------------------------
    def __enter__(self) -> "MockProvider":
        provider = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args: Any) -> None:
                return

            def do_POST(self) -> None:  # noqa: N802
                length = int(self.headers.get("Content-Length") or 0)
                payload = json.loads(self.rfile.read(length) or b"{}")
                provider.requests.append(payload)
                if provider.responder is not None:
                    message = provider.responder(payload)
                elif provider.responses:
                    message = provider.responses.pop(0)
                else:
                    message = {"role": "assistant", "content": "ok"}
                body = json.dumps(
                    {
                        "id": "mock-1",
                        "object": "chat.completion",
                        "model": payload.get("model", "mock"),
                        "choices": [
                            {
                                "index": 0,
                                "message": message,
                                "finish_reason": "tool_calls" if message.get("tool_calls") else "stop",
                            }
                        ],
                        "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                    }
                ).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self) -> None:  # noqa: N802
                body = json.dumps(
                    {"object": "list", "data": [{"id": "mock", "object": "model"}]}
                ).encode()
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def __exit__(self, *exc: Any) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()

    @property
    def base_url(self) -> str:
        assert self._server is not None
        host, port = self._server.server_address
        return f"http://{host}:{port}/v1"

    # -- helpers -------------------------------------------------------
    def tool_names(self, request_index: int = -1) -> list[str]:
        request = self.requests[request_index]
        return [item["function"]["name"] for item in request.get("tools", [])]

    def messages_text(self, request_index: int = -1) -> str:
        request = self.requests[request_index]
        return "\n".join(str(item.get("content") or "") for item in request["messages"])

    def tool_call_response(
        self, name: str, arguments: dict[str, Any], call_id: str = "call-1"
    ) -> dict[str, Any]:
        return {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": call_id,
                    "type": "function",
                    "function": {
                        "name": name,
                        "arguments": json.dumps(arguments),
                    },
                }
            ],
        }

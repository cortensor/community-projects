"""A scriptable, OpenAI-compatible model server for offline tests and demos.

It records every request body it receives and answers through a script, so tests can
count requests, inject failures and return exact outputs without any network access.
"""

from __future__ import annotations

import argparse
import json
import sys
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


@dataclass
class StubReply:
    status: int = 200
    content: str | None = None
    tool_arguments: dict | None = None  # reply with a tool call instead of text
    tool_name: str | None = None        # which tool; default: the one the request forces
    delay: float = 0.0
    headers: dict[str, str] | None = None  # extra reply headers of a failure, such as Retry-After


Script = Callable[[dict], StubReply]


class QuietServer(ThreadingHTTPServer):
    """A threading HTTP server that says nothing when a caller hangs up before the reply:
    on a slow provider that is ordinary, and a traceback for it only hides real errors."""

    daemon_threads = True

    def handle_error(self, request: object, client_address: object) -> None:
        if isinstance(sys.exc_info()[1], ConnectionError):
            return
        super().handle_error(request, client_address)


def _minimal_value(schema: dict) -> Any:
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((k for k in kind if k != "null"), "string")
    if "enum" in schema:
        return schema["enum"][0]
    if kind == "object" or "properties" in schema:
        props = schema.get("properties", {})
        required = schema.get("required", list(props))
        return {name: _minimal_value(props.get(name, {})) for name in required}
    if kind == "array":
        return []
    if kind == "integer":
        return 0
    if kind == "number":
        return 0.0
    if kind == "boolean":
        return False
    return "ok"


def _forced_tool(body: dict) -> dict | None:
    choice = body.get("tool_choice")
    if not isinstance(choice, dict):
        return None
    name = (choice.get("function") or {}).get("name")
    for tool in body.get("tools") or []:
        fn = tool.get("function") or {}
        if fn.get("name") == name:
            return fn
    return None


def request_kind(body: dict) -> str:
    """Which of OpenMinion 0.1.27's own requests this is, told from what is on the wire:
    "entry" (the answer), "freshness_classify", or "fact_extraction"."""
    if body.get("tool_choice") == "auto":
        return "entry"
    system = " ".join(
        m.get("content") or "" for m in body.get("messages") or []
        if m.get("role") == "system" and isinstance(m.get("content"), str)
    )
    return "freshness_classify" if "freshness-routing classifier" in system else "fact_extraction"


def default_script(body: dict) -> StubReply:
    """Fill a forced tool's schema with minimal values, else say "ok".

    This satisfies OpenMinion's internal classifier requests and untyped turns. A turn with
    an `output_type` needs a script that returns matching JSON for the answer request.
    """
    fn = _forced_tool(body)
    if fn is not None:
        return StubReply(content=json.dumps(_minimal_value(fn.get("parameters") or {})))
    return StubReply(content="ok")


class StubModel:
    def __init__(self, port: int = 0, script: Script | None = None) -> None:
        self.script: Script = script or default_script
        self.requests: list[dict] = []
        self._lock = threading.Lock()
        self._server = QuietServer(("127.0.0.1", port), self._handler())
        self.port = self._server.server_address[1]
        self.url = f"http://127.0.0.1:{self.port}/v1"
        self._thread: threading.Thread | None = None

    def reset(self) -> None:
        with self._lock:
            self.requests.clear()
        self.script = default_script

    def start(self) -> StubModel:
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        return self

    def stop(self) -> None:
        self._server.shutdown()
        self._server.server_close()

    def __enter__(self) -> StubModel:
        return self.start()

    def __exit__(self, *exc: object) -> None:
        self.stop()

    def _handler(self) -> type[BaseHTTPRequestHandler]:
        stub = self

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args: object) -> None:
                pass

            def do_GET(self) -> None:
                self._json(200, {"object": "list", "data": [{"id": "stub-1", "object": "model"}]})

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length", "0"))
                try:
                    body = json.loads(self.rfile.read(length) or b"{}")
                except ValueError:
                    body = {}
                with stub._lock:
                    stub.requests.append(body)
                try:
                    reply = stub.script(body)
                except Exception as exc:  # a broken script must not hang the client
                    reply = StubReply(status=500, content=f"stub script error: {exc}")
                if reply.delay:
                    time.sleep(reply.delay)
                if reply.status != 200:
                    self._json(
                        reply.status,
                        {"error": {"message": reply.content or "stub failure", "type": "stub_error"}},
                        reply.headers,
                    )
                    return
                message = _message(body, reply)
                model = body.get("model", "stub-1")
                usage = {"prompt_tokens": 10, "completion_tokens": 10, "total_tokens": 20}
                if body.get("stream"):
                    self._stream(model, message, usage)
                    return
                finish = "tool_calls" if message.get("tool_calls") else "stop"
                self._json(
                    200,
                    {
                        "id": "stub-completion",
                        "object": "chat.completion",
                        "model": model,
                        "choices": [{"index": 0, "message": message, "finish_reason": finish}],
                        "usage": usage,
                    },
                )

            def _stream(self, model: str, message: dict, usage: dict) -> None:
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.send_header("Connection", "close")
                self.end_headers()
                delta = {k: v for k, v in message.items() if v is not None}
                if "tool_calls" in delta:
                    delta["tool_calls"] = [{"index": 0, **c} for c in delta["tool_calls"]]
                finish = "tool_calls" if message.get("tool_calls") else "stop"
                chunks = [
                    {"choices": [{"index": 0, "delta": delta, "finish_reason": None}]},
                    {"choices": [{"index": 0, "delta": {}, "finish_reason": finish}], "usage": usage},
                ]
                for chunk in chunks:
                    chunk.update({"id": "stub-completion", "object": "chat.completion.chunk", "model": model})
                    self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
                self.wfile.write(b"data: [DONE]\n\n")
                self.close_connection = True

            def _json(self, code: int, obj: dict, headers: dict[str, str] | None = None) -> None:
                raw = json.dumps(obj).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                for name, value in (headers or {}).items():
                    self.send_header(name, value)
                self.end_headers()
                self.wfile.write(raw)

        return Handler


def _message(body: dict, reply: StubReply) -> dict:
    if reply.tool_arguments is not None:
        fn = _forced_tool(body) or {}
        return {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_stub_1",
                    "type": "function",
                    "function": {
                        "name": reply.tool_name or fn.get("name", "submit_output"),
                        "arguments": json.dumps(reply.tool_arguments),
                    },
                }
            ],
        }
    return {"role": "assistant", "content": reply.content if reply.content is not None else "ok"}


def main() -> None:
    parser = argparse.ArgumentParser(description="Offline OpenAI-compatible stub model.")
    parser.add_argument("--port", type=int, default=0)
    args = parser.parse_args()
    stub = StubModel(port=args.port).start()
    print(f"port {stub.port}", flush=True)
    try:
        while True:
            time.sleep(3600)
    except KeyboardInterrupt:
        stub.stop()


if __name__ == "__main__":
    main()

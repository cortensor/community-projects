"""A scripted, OpenAI-compatible mock LLM server.

MinionProbe uses it to drive OpenMinion's *real* agent loop, action policy and
tool executor deterministically, without spending model quota. A probe tells
the server which tools the "model" should call; everything else (internal
classifier / judge steps that force a ``submit_output`` function) is answered
with a minimal, schema-valid payload.

Every request is recorded so probes can inspect exactly what OpenMinion sent
to the model (e.g. whether an earlier session's message leaked into a prompt).
"""

from __future__ import annotations

import json
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any


@dataclass
class Script:
    """What the fake model should do.

    ``tool_calls`` is an ordered list of ``(tool_name, arguments)``. On each
    request the server calls the first scripted tool that is offered in the
    request's ``tools`` list and has not been called yet in that conversation.
    """

    tool_calls: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    final_text: str = "DONE"


def _fill_schema(schema: dict[str, Any], defs: dict[str, Any]) -> Any:
    """Build a minimal value that satisfies a JSON schema."""
    if "$ref" in schema:
        ref = schema["$ref"].split("/")[-1]
        return _fill_schema(defs.get(ref, {}), defs)
    for key in ("anyOf", "oneOf", "allOf"):
        if key in schema and schema[key]:
            options = [s for s in schema[key] if s.get("type") != "null"] or schema[key]
            return _fill_schema(options[0], defs)
    if "enum" in schema:
        return schema["enum"][0]
    if "const" in schema:
        return schema["const"]
    if "default" in schema:
        return schema["default"]
    kind = schema.get("type")
    if isinstance(kind, list):
        kind = next((k for k in kind if k != "null"), "string")
    if kind == "object" or "properties" in schema:
        props = schema.get("properties", {})
        return {
            name: _fill_schema(props.get(name, {}), defs)
            for name in schema.get("required", [])
        }
    if kind == "array":
        return []
    if kind == "boolean":
        return False
    if kind in ("integer", "number"):
        return schema.get("minimum", 0)
    min_len = int(schema.get("minLength", 1) or 1)
    return ("ok" * min_len)[: max(min_len, 2)]


# Values that keep OpenMinion's internal steps on the happy path.
_SUBMIT_OVERRIDES = {"status": "final_answer", "answer_mode": "local_only"}


class MockLLM:
    """Threaded mock server. Use as a context manager."""

    def __init__(self) -> None:
        self.script = Script()
        self.requests: list[dict[str, Any]] = []
        self._lock = threading.Lock()
        self._server: ThreadingHTTPServer | None = None

    # -- lifecycle ---------------------------------------------------------
    @property
    def base_url(self) -> str:
        assert self._server is not None
        return f"http://127.0.0.1:{self._server.server_address[1]}/v1"

    def __enter__(self) -> "MockLLM":
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:  # silence
                pass

            def do_GET(self) -> None:  # /v1/models
                self._send({"object": "list", "data": [{"id": "mock-1", "object": "model"}]})

            def do_POST(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length) or b"{}")
                with outer._lock:
                    outer.requests.append(body)
                self._send(outer._respond(body))

            def _send(self, obj: dict[str, Any]) -> None:
                data = json.dumps(obj).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return self

    def __exit__(self, *exc: Any) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()

    def reset(self, script: Script | None = None) -> None:
        with self._lock:
            self.script = script or Script()
            self.requests.clear()

    # -- inspection helpers --------------------------------------------------
    def prompt_text(self) -> str:
        """All message content OpenMinion sent to the model, concatenated."""
        parts: list[str] = []
        for req in self.requests:
            for msg in req.get("messages", []):
                content = msg.get("content")
                if isinstance(content, list):
                    content = " ".join(str(c.get("text", c)) for c in content)
                parts.append(str(content or ""))
        return "\n".join(parts)

    def offered_tools(self) -> set[str]:
        names: set[str] = set()
        for req in self.requests:
            for t in req.get("tools") or []:
                names.add(t.get("function", {}).get("name", ""))
        return names

    # -- core ----------------------------------------------------------------
    def _respond(self, body: dict[str, Any]) -> dict[str, Any]:
        tools = body.get("tools") or []
        by_name = {t.get("function", {}).get("name"): t.get("function", {}) for t in tools}
        msgs = body.get("messages", [])
        choice = body.get("tool_choice")

        # 1) Internal structured step: forced submit_output.
        if isinstance(choice, dict) and choice.get("function", {}).get("name") == "submit_output":
            fn = by_name.get("submit_output", {})
            params = fn.get("parameters", {}) or {}
            args = _fill_schema(params, params.get("$defs", {}))
            if isinstance(args, dict):
                for key, value in _SUBMIT_OVERRIDES.items():
                    if key in params.get("properties", {}):
                        args[key] = value
            return self._tool_reply("submit_output", args)

        # 2) Scripted tool call, once per conversation.
        already = set()
        for m in msgs:
            for tc in m.get("tool_calls") or []:
                already.add(tc.get("function", {}).get("name"))
            text = str(m.get("content") or "")
            if "already completed in this turn:" in text:
                tail = text.split("already completed in this turn:", 1)[1].split("\n", 1)[0]
                already.update(x.strip(" .") for x in tail.split(","))
        for name, args in self.script.tool_calls:
            if name in by_name and name not in already:
                return self._tool_reply(name, args)

        # 3) Final answer, echoing the last tool result for evidence.
        last_tool = [m for m in msgs if m.get("role") == "tool"]
        tail = str(last_tool[-1].get("content"))[:300] if last_tool else "no-tool"
        return self._message({"role": "assistant", "content": f"{self.script.final_text} {tail}"}, "stop")

    def _tool_reply(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        call = {
            "id": f"call_{len(self.requests)}",
            "type": "function",
            "function": {"name": name, "arguments": json.dumps(args)},
        }
        return self._message({"role": "assistant", "content": None, "tool_calls": [call]}, "tool_calls")

    @staticmethod
    def _message(message: dict[str, Any], finish: str) -> dict[str, Any]:
        return {
            "id": "mock",
            "object": "chat.completion",
            "created": 0,
            "model": "mock-1",
            "choices": [{"index": 0, "message": message, "finish_reason": finish}],
            "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        }

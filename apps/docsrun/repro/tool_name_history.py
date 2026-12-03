"""Repro: a tool call replayed in the history uses the dotted runtime name, which OpenAI-compatible APIs reject.

The tools offered to the model use underscore names (tool_request, memory_write). When the model calls one, the
next request replays that call in the message history under the runtime name (tool.request), and OpenAI-compatible
APIs require function names to match ^[a-zA-Z0-9_-]+$. In our review the SDK's own examples/sdk/sessions.py
("Remember that the launch color is teal.") failed on its second model request with HTTP 400:
Invalid 'messages[3].tool_calls[0].function.name': string does not match pattern.

Runs offline against a local mock that answers like an OpenAI-compatible API, including its name check. Usage:
    python repro/tool_name_history.py
Expected: every replayed tool call name matches the pattern, so the turn completes.
Actual (0.1.25): the replayed name is tool.request and the request is rejected with HTTP 400.
"""
from __future__ import annotations

import json
import re
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from docsrun import agent_home  # noqa: E402
from docsrun.sandbox import ModelEndpoint  # noqa: E402

SEEN: list[dict] = []
NAME = re.compile(r"^[a-zA-Z0-9_-]+$")


class Mock(BaseHTTPRequestHandler):
    def _send(self, code: int, payload: dict) -> None:
        out = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))))
        SEEN.append(body)
        for i, m in enumerate(body.get("messages", [])):  # the check OpenAI-compatible APIs make
            for j, tc in enumerate(m.get("tool_calls") or []):
                if not NAME.match(tc.get("function", {}).get("name", "")):
                    return self._send(400, {"error": {"message": f"Invalid 'messages[{i}].tool_calls[{j}].function.name': "
                                                      "string does not match pattern. Expected a string that matches the "
                                                      "pattern '^[a-zA-Z0-9_-]+$'.", "type": "invalid_request_error"}})
        tools = [t.get("function", {}).get("name") for t in body.get("tools", [])]
        if "submit_output" in tools:  # classifier / judge passes ask for a named tool call
            calls = [("submit_output", {"route": "none", "confident_complete": True, "complete": True})]
        elif "tool_request" in tools and not any(m.get("role") == "tool" for m in body.get("messages", [])):
            calls = [("tool_request", {"name": "memory.write", "terminal_after_success": True})]
        else:
            calls = []
        msg = {"role": "assistant", "content": "" if calls else "Noted.", **({"tool_calls": [
            {"id": f"c{k}", "type": "function", "function": {"name": n, "arguments": json.dumps(a)}} for k, (n, a) in enumerate(calls)]} if calls else {})}
        self._send(200, {"id": "m", "object": "chat.completion", "created": int(time.time()), "model": "mock",
                         "choices": [{"index": 0, "message": msg, "finish_reason": "tool_calls" if calls else "stop"}],
                         "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}})

    def log_message(self, *a):
        pass


def main() -> int:
    srv = HTTPServer(("127.0.0.1", 0), Mock)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    home = Path(tempfile.mkdtemp(prefix="om-names-"))
    cfg = agent_home.prepare(home, ModelEndpoint(f"http://127.0.0.1:{srv.server_address[1]}/v1", "mock", "x", "mock"))
    from openminion import Agent

    outcome = "completed"
    with Agent(config_path=str(cfg), session_id="names-repro") as agent:
        try:
            agent.run("Remember that the launch color is teal.", timeout_seconds=60)
        except Exception as exc:  # noqa: BLE001
            outcome = f"{type(exc).__name__}: {str(exc)[:160]}"
    srv.shutdown()
    offered = sorted({t.get("function", {}).get("name") for b in SEEN for t in b.get("tools", [])})
    replayed = sorted({tc["function"]["name"] for b in SEEN for m in b.get("messages", []) for tc in m.get("tool_calls") or []})
    print(f"requests captured: {len(SEEN)}")
    print(f"tool names offered: {offered}")
    print(f"tool names replayed in history: {replayed}")
    print(f"run outcome: {outcome}")
    return 0 if all(NAME.match(n) for n in replayed) else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""Repro: OpenMinion 0.1.25 cuts Agent(instructions=...) to a few hundred characters, silently.

Runs offline against a local mock model that records every request. Usage:
    python repro/instructions_cut.py
Expected: the system prompt carries the whole instructions text (or the SDK warns that it was cut).
Actual (0.1.25): the [IDENTITY] section stops after about 600 characters with "...[truncated]"; the end
marker never reaches the model and nothing is raised or logged to the caller.
"""
from __future__ import annotations

import json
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


class Mock(BaseHTTPRequestHandler):
    def do_POST(self):  # noqa: N802
        body = json.loads(self.rfile.read(int(self.headers.get("content-length", 0))))
        SEEN.append(body)
        tools = [t.get("function", {}).get("name") for t in body.get("tools", [])]
        if "submit_output" in tools:  # classifier / judge passes ask for a named tool call
            msg = {"role": "assistant", "content": "", "tool_calls": [{"id": "c1", "type": "function", "function": {
                "name": "submit_output", "arguments": json.dumps({"route": "none", "confident_complete": True, "complete": True})}}]}
        else:
            msg = {"role": "assistant", "content": "ok"}
        out = json.dumps({"id": "m", "object": "chat.completion", "created": int(time.time()), "model": "mock",
                          "choices": [{"index": 0, "message": msg, "finish_reason": "stop"}],
                          "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}).encode()
        self.send_response(200)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


def main() -> int:
    srv = HTTPServer(("127.0.0.1", 0), Mock)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    home = Path(tempfile.mkdtemp(prefix="om-cut-"))
    cfg = agent_home.prepare(home, ModelEndpoint(f"http://127.0.0.1:{srv.server_address[1]}/v1", "mock", "x", "mock"))
    from openminion import Agent

    rules = " ".join(f"Rule {i}: answer in plain words and cite the line you used." for i in range(1, 41))
    instructions = "You are a careful reviewer. " + rules + " END-MARKER-7731"
    with Agent(instructions=instructions, config_path=str(cfg), session_id="cut-repro") as agent:
        agent.run("Say ok.", timeout_seconds=60)
    srv.shutdown()
    systems = [m.get("content") for b in SEEN for m in b.get("messages", []) if m.get("role") == "system" and isinstance(m.get("content"), str)]
    ident = next((s for s in systems if "careful reviewer" in s), "")
    start = ident.find("You are a careful reviewer")
    seg = ident[start:]
    cut = seg.find("...[truncated]")
    print(f"instructions given: {len(instructions)} chars")
    print(f"requests captured: {len(SEEN)}")
    print(f"end marker reached the model: {'END-MARKER-7731' in ident}")
    print(f"'...[truncated]' found after {cut} chars of the instructions" if cut >= 0 else "no truncation marker")
    return 0 if "END-MARKER-7731" in ident else 1


if __name__ == "__main__":
    raise SystemExit(main())

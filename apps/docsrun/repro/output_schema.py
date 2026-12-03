"""Repro: Agent(output_type=...) never tells the model the output schema.

OpenMinion 0.1.25 validates the final reply against output_type after the turn, but no request carries the
schema: not in a response_format, not in a tool, not in the prompt. The model learns the shape only if the
caller repeats it in the instructions (which are also cut short, see instructions_cut.py). The SDK's own
examples/sdk/error_handling.py failed this way in our review: the model answered in prose and the run ended with
AgentOutputValidationError.

Runs offline against a local mock model that records every request. Usage:
    python repro/output_schema.py
Expected: some request carries the Pydantic schema (field names or a response_format).
Actual (0.1.25): none does.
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
    from pydantic import BaseModel

    class Answer(BaseModel):  # field names no prompt would contain by chance
        zebra_answer: str
        quokka_confidence: float

    srv = HTTPServer(("127.0.0.1", 0), Mock)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    home = Path(tempfile.mkdtemp(prefix="om-schema-"))
    cfg = agent_home.prepare(home, ModelEndpoint(f"http://127.0.0.1:{srv.server_address[1]}/v1", "mock", "x", "mock"))
    from openminion import Agent, AgentOutputValidationError

    outcome = "validated"
    with Agent(instructions="Answer the question.", output_type=Answer, config_path=str(cfg), session_id="schema-repro") as agent:
        try:
            agent.run("What is OpenMinion?", timeout_seconds=60)
        except AgentOutputValidationError as exc:
            outcome = f"AgentOutputValidationError ({str(exc)[:60]}...)"
    srv.shutdown()
    blob = json.dumps(SEEN)
    print(f"requests captured: {len(SEEN)}")
    print(f"schema field names in any request: {'zebra_answer' in blob or 'quokka_confidence' in blob}")
    print(f"response_format in any request: {any('response_format' in b for b in SEEN)}")
    print(f"run outcome: {outcome}")
    return 0 if "zebra_answer" in blob else 1


if __name__ == "__main__":
    raise SystemExit(main())

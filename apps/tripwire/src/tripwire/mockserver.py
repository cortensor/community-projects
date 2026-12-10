"""MOCK OpenAI-compatible server. Used only by Tripwire's own tests and the offline
`--provider mock` demo path. Anything produced with it is labelled MOCK in reports
and must never be presented as a real model or as Cortensor Portal."""
from __future__ import annotations
import json, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import Callable

# policy(request_body, call_index) -> {"tool": name, "args": {...}} or {"text": "..."}
Policy = Callable[[dict, int], dict]


class MockServer:
    def __init__(self, policy: Policy, main_tools: set[str]) -> None:
        self.policy, self.main_tools = policy, set(main_tools)
        self.requests: list[dict] = []
        self._i = 0
        outer = self

        class H(BaseHTTPRequestHandler):
            def log_message(self, *a):  # silence
                pass

            def do_POST(self):
                body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
                outer.requests.append(body)
                names = {t["function"]["name"] for t in body.get("tools", [])}
                if outer.main_tools and not (names & outer.main_tools):
                    step = {"text": "{}"}          # SDK sidecar request: neutral reply
                else:
                    step = outer.policy(body, outer._i)
                    outer._i += 1
                if step.get("tool"):
                    msg = {"role": "assistant", "content": None, "tool_calls": [{
                        "id": f"call_{outer._i}", "type": "function",
                        "function": {"name": step["tool"], "arguments": json.dumps(step["args"])}}]}
                    fin = "tool_calls"
                else:
                    msg, fin = {"role": "assistant", "content": step.get("text", "done")}, "stop"
                out = {"id": "mock", "object": "chat.completion", "created": 0,
                       "model": body.get("model", "mock"),
                       "choices": [{"index": 0, "message": msg, "finish_reason": fin}],
                       "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}
                data = json.dumps(out).encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.srv = HTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.srv.server_address[1]}/v1"

    def reset(self) -> None:
        self._i = 0
        self.requests.clear()

    def close(self) -> None:
        self.srv.shutdown()

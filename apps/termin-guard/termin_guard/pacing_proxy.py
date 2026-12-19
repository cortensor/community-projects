"""Pacing proxy for the zero-key endpoint's free limit (1 reply / 45s / network).

Forwards OpenAI-compatible requests to text.pollinations.ai via curl,
serializing chat-completion calls at least INTERVAL seconds apart so
multi-step agent runs do not die on HTTP 402 FREE_LIMIT. Stdlib only.
Run: python -m termin_guard.pacing_proxy [port]
Then point the provider base_url at http://127.0.0.1:<port>/openai
"""
import json, os, subprocess, sys, threading, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

UPSTREAM = "https://text.pollinations.ai"
INTERVAL = 46.0
_lock = threading.Lock()
_last = [0.0]

class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def _handle(self):
        body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
        with _lock:
            if "chat/completions" in self.path:
                wait = _last[0] + INTERVAL - time.time()
                if wait > 0:
                    print(f"[pacing] waiting {wait:.0f}s", flush=True); time.sleep(wait)
                _last[0] = time.time()
            # SDK may echo the response model id (e.g. openai/gpt-6-luna:classic)
            # back as the request model, which upstream rejects; normalize it.
            try:
                d = json.loads(body or b"{}")
                if "chat/completions" in self.path:
                    d["model"] = "openai-fast"
                    # Upstream rejects tool-bearing requests (alias bug);
                    # the SDK brain protocol carries tool intent in text.
                    d.pop("tools", None); d.pop("tool_choice", None)
                    # Upstream alias bug triggers on system-role messages
                    # (reproduced with curl); fold them into user turns.
                    for m in d.get("messages", []):
                        if m.get("role") in ("system", "developer"):
                            m["role"] = "user"
                        if m.get("role") == "tool":
                            m["role"] = "user"
                    body = json.dumps(d).encode()
            except Exception:
                pass
            env = dict(os.environ, NO_PROXY="localhost,127.0.0.1",
                       no_proxy="localhost,127.0.0.1")
            p = subprocess.run(
                ["curl", "-s", "-m", "240", "-w", "\n%{http_code}",
                 "-X", self.command, UPSTREAM + self.path,
                 "-H", "Content-Type: application/json",
                 "-H", "Authorization: " + self.headers.get(
                     "Authorization", "Bearer pollinations-public-free"),
                 "--data-binary", "@-"],
                input=body, capture_output=True, env=env)
            out = p.stdout
            data, _, code = out.rpartition(b"\n")
            code = int(code) if code.strip().isdigit() else 502
            if not data:
                data = b'{"error":{"message":"upstream empty"}}'
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers(); self.wfile.write(data)
    do_GET = do_POST = _handle

if __name__ == "__main__":
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 8791
    print(f"pacing proxy on 127.0.0.1:{port} -> {UPSTREAM} (interval {INTERVAL}s)", flush=True)
    ThreadingHTTPServer(("127.0.0.1", port), H).serve_forever()

"""#717 Provider retry ignores Retry-After on 429, so a per-minute rate limit always ends the turn.

Bug signal: a local fake OpenAI-compatible server answers the first chat request with
429 + Retry-After: 2; the retry arrives well under 2s later (exponential 0.3s step).
Fixed: the retry waits >= ~2s (honours Retry-After) and the turn succeeds.
Source: reporter's repro_retry_after.py adapted (1 limited answer, 127.0.0.1 only, no real key).
"""
import json
import os
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

RETRY_AFTER = 2
ARRIVALS = []


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        self._send(200, {"object": "list", "data": [{"id": "fake-model", "object": "model"}]})

    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        ARRIVALS.append(time.monotonic())
        if len(ARRIVALS) <= 1:
            self._send(429, {"error": {"message": "Rate limit reached.", "type": "tokens",
                                       "code": "rate_limit_exceeded"}}, {"Retry-After": str(RETRY_AFTER)})
            return
        self._send(200, {
            "id": "chatcmpl-1", "object": "chat.completion", "created": int(time.time()), "model": "fake-model",
            "choices": [{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "ok"}}],
            "usage": {"prompt_tokens": 10, "completion_tokens": 1, "total_tokens": 11},
        })

    def _send(self, status, body, headers=None):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(data)


server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
port = server.server_address[1]
threading.Thread(target=server.serve_forever, daemon=True).start()

home = Path(os.environ.get("OPENMINION_HOME") or os.getcwd())
env = {**os.environ, "OPENMINION_HOME": str(home), "OPENMINION_DATA_ROOT": str(home / ".openminion"),
       "OPENAI_API_KEY": "not-a-real-key"}
# `config init` instead of the reporter's `setup`: setup spends ~55s here on unrelated probes.
p = subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "openai"],
                   env=env, capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
cfg_path = home / ".openminion" / "agents.json"
if not cfg_path.exists():
    print(f"config init failed rc={p.returncode}: {(p.stdout + p.stderr)[-300:]}")
    sys.exit(2)
cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
base = f"http://127.0.0.1:{port}/v1"
cfg["providers"]["openai"]["base_url"] = base
cfg["providers"]["openai"]["model"] = "fake-model"
agent_id = next(iter(cfg["agents"]))
for conn in cfg["agents"][agent_id].get("model_connections", {}).values():
    conn.setdefault("provider_config_overrides", {})["base_url"] = base
cfg.setdefault("brain", {})["auto_fact_extraction"] = {"enabled": False}
cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
os.environ.update(env)

from openminion import Agent, ProviderError  # noqa: E402

outcome = ""
try:
    with Agent(config_path=str(cfg_path), agent_id=agent_id, instructions="Reply with ok.") as agent:
        outcome = f"turn ok: {agent.run('Say ok.').text!r}"
except ProviderError as exc:
    outcome = f"ProviderError {exc.code}"
finally:
    server.shutdown()

if len(ARRIVALS) < 2:
    print(f"no retry observed ({len(ARRIVALS)} requests); {outcome}")
    sys.exit(2)
gap = ARRIVALS[1] - ARRIVALS[0]
desc = f"gap after 429 = {gap:.2f}s (Retry-After {RETRY_AFTER}s), requests={len(ARRIVALS)}, {outcome}"
if gap >= RETRY_AFTER - 0.2:
    if not outcome.startswith("turn ok"):
        print(f"retry waited but the turn did not reply: {desc}")
        sys.exit(2)
    print(f"FIXED: {desc}")
    sys.exit(0)
print(f"BUG: {desc}")
sys.exit(1)

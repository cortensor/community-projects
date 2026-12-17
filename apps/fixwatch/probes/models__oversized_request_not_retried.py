"""models: an HTTP 413 "request too large" from an OpenAI-compatible provider fails fast and reaches the caller.

A local HTTP server on 127.0.0.1 answers every chat-completions request with 413 and Groq's body for a
request over the tokens-per-minute limit ("Limit 8000, Requested 9168"). The openai provider points at it.
A request that is larger than the limit can never succeed on retry, so it should not be sent again.
PASS: the server is hit once and the caller sees the 413 (status_code 413 in the error details or message).
FAIL: the request is retried (more than one hit), or the caller gets no 413 (e.g. only TurnTimeoutError).
"""
import json
import os
import subprocess
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

sys.excepthook = lambda t, v, tb: (traceback.print_exception(t, v, tb), sys.stderr.flush(), os._exit(3))


def na(what):  # exit 3: the API under test does not exist yet (report shows n/a)
    print(f"{what} not in this version")
    sys.exit(3)


init = subprocess.run([sys.executable, "-m", "openminion", "config", "init", "--provider", "echo"],
                      capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
if init.returncode:
    print(f"config init failed rc={init.returncode} {init.stderr[-200:]}")
    sys.exit(3)
CFG = os.path.join(os.environ["OPENMINION_HOME"], ".openminion", "agents.json")

BODY = json.dumps({"error": {
    "message": "Request too large for model `fw-model-1` in organization `org_fwprobe` service tier `on_demand` "
               "on tokens per minute (TPM): Limit 8000, Requested 9168, please reduce your message size and try again.",
    "type": "tokens", "code": "rate_limit_exceeded"}}).encode()
hits = []


class TooLarge(BaseHTTPRequestHandler):
    def do_POST(self):
        self.rfile.read(int(self.headers.get("Content-Length") or 0))
        hits.append(time.monotonic())
        self.send_response(413)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(BODY)))
        self.end_headers()
        self.wfile.write(BODY)

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), TooLarge)
threading.Thread(target=srv.serve_forever, daemon=True).start()
# offline guard: anything not sent to 127.0.0.1 goes to a dead proxy (older wheels ignore base_url)
os.environ["NO_PROXY"] = os.environ["no_proxy"] = "127.0.0.1,localhost"
for k in ("HTTP_PROXY", "HTTPS_PROXY", "ALL_PROXY", "http_proxy", "https_proxy", "all_proxy"):
    os.environ[k] = "http://127.0.0.1:9"
os.environ["OPENAI_API_KEY"] = "sk-fw-probe"  # older wheels read the key only from the env; the server ignores it

cfg = json.load(open(CFG, encoding="utf-8"))
if "openai" not in (cfg.get("providers") or {}):
    na("providers.openai in agents.json")
agent_id = cfg.get("default_agent") or next(iter(cfg["agents"]))
cfg["agents"][agent_id]["provider"] = "openai"
cfg["providers"]["openai"].update(model="fw-model-1", base_url=f"http://127.0.0.1:{srv.server_port}/v1",
                                  api_key="sk-fw-probe")
with open(CFG, "w", encoding="utf-8") as f:
    json.dump(cfg, f, indent=2)

from openminion import Agent

t0 = time.monotonic()
seen, got_413 = "", False
try:
    with Agent(session_id="fwprobe") as agent:
        res = agent.run("hello", timeout_seconds=20)
    md = dict(getattr(res, "metadata", {}) or {})
    seen = f"returned run_state={res.run_state} error_code={md.get('error_code')} metadata={str(md)[:300]}"
    got_413 = md.get("status_code") == 413 or "HTTP 413" in str(md.get("error") or "")
except Exception as e:
    d = dict(getattr(e, "details", {}) or {})
    seen = f"raised {type(e).__name__} code={getattr(e, 'code', None)} status_code={d.get('status_code')} msg={str(e)[:150]}"
    got_413 = d.get("status_code") == 413 or "HTTP 413" in str(e)
took = time.monotonic() - t0
if not hits:
    print(f"the openai provider never reached the local server; {seen}")
    sys.stdout.flush()
    os._exit(3)
gaps = [round(b - a, 1) for a, b in zip(hits, hits[1:])]
ok = len(hits) == 1 and got_413
print(f"{'FIXED' if ok else 'BUG'}: HTTP 413 request-too-large is not retried and reaches the caller; "
      f"server_hits={len(hits)} gaps_s={gaps} took={took:.1f}s 413_seen={got_413} {seen}")
sys.stdout.flush()
os._exit(0 if ok else 1)

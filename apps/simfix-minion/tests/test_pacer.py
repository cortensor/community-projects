import json
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from simfix.pacer import start_pacer


def _flaky_upstream(fail_times):
    seen = {"n": 0, "auth": [], "times": []}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_POST(self):
            self.rfile.read(int(self.headers.get("Content-Length") or 0))
            seen["n"] += 1
            seen["auth"].append(self.headers.get("Authorization"))
            seen["times"].append(time.monotonic())
            if seen["n"] <= fail_times:
                self.send_response(429)
                self.send_header("Retry-After", "1")
                self.send_header("Content-Length", "2")
                self.end_headers()
                self.wfile.write(b"{}")
                return
            body = json.dumps({"ok": self.path}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}/v1", seen


def _post(url):
    req = urllib.request.Request(url, data=b"{}", headers={"Authorization": "Bearer k",
                                                         "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.status, json.loads(r.read())


def test_pacer_waits_out_429_and_keeps_auth(monkeypatch):
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        monkeypatch.delenv(k, raising=False)
    up, url, seen = _flaky_upstream(fail_times=1)
    p, local = start_pacer(url, min_interval=0, log=open("/dev/null", "w"))
    try:
        status, body = _post(local + "/chat/completions")
        assert status == 200 and body == {"ok": "/v1/chat/completions"}
        assert seen["n"] == 2 and seen["auth"] == ["Bearer k", "Bearer k"]
        assert seen["times"][1] - seen["times"][0] >= 0.9      # honoured Retry-After
    finally:
        p.shutdown(); up.shutdown()


def test_pacer_spaces_requests(monkeypatch):
    for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
        monkeypatch.delenv(k, raising=False)
    up, url, seen = _flaky_upstream(fail_times=0)
    p, local = start_pacer(url, min_interval=0.5)
    try:
        _post(local + "/chat/completions"); _post(local + "/chat/completions")
        assert seen["times"][1] - seen["times"][0] >= 0.45
    finally:
        p.shutdown(); up.shutdown()


def test_pacer_runs_standalone(monkeypatch):
    """`python -m simfix.pacer` works on its own, for any OpenAI-compatible client."""
    import os
    import re
    import subprocess
    import sys
    from pathlib import Path
    env = {k: v for k, v in os.environ.items() if k.lower() not in ("http_proxy", "https_proxy")}
    env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "app")
    up, url, seen = _flaky_upstream(fail_times=1)
    proc = subprocess.Popen([sys.executable, "-m", "simfix.pacer", "--upstream", url, "--port", "0"],
                            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, text=True, env=env)
    try:
        line = proc.stdout.readline()
        local = re.search(r"(http://127\.0\.0\.1:\d+)", line).group(1)
        for k in ("HTTP_PROXY", "HTTPS_PROXY", "http_proxy", "https_proxy"):
            monkeypatch.delenv(k, raising=False)
        status, body = _post(local + "/chat/completions")
        assert status == 200 and body == {"ok": "/v1/chat/completions"}
        assert seen["n"] == 2 and seen["auth"] == ["Bearer k", "Bearer k"]
    finally:
        proc.terminate(); proc.wait(timeout=10); up.shutdown()

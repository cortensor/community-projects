#!/usr/bin/env python3
"""Tiny stdlib HTTP server for the MinionHelp demo recording.

Serves the terminal page and a live tail of the current demo step's log:
  GET /                -> terminal.html
  POST /api/start?step=<id> -> starts demo-step.sh <id> (detached), 409 if busy
  GET /api/tail?step=<id>&pos=<n> -> {"pos": <bytes>, "done": bool, "text": "..."}
  GET /api/status?step=<id> -> {"running": bool, "log_bytes": int}

No dependencies; run from the video/ directory:
  python3 server.py  (listens on 127.0.0.1:8899)
"""
import json
import os
import subprocess
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse, parse_qs

HERE = os.path.dirname(os.path.abspath(__file__))
LOGDIR = "/tmp/minionhelp-video"
PORT = 8899
STEPS = {"version", "q1", "q2", "q3"}
PROCS: dict[str, subprocess.Popen] = {}


def log_path(step: str) -> str:
    return os.path.join(LOGDIR, step + ".log")


def read_tail(step: str, pos: int) -> tuple[int, str]:
    path = log_path(step)
    if not os.path.exists(path):
        return 0, ""
    with open(path, "rb") as fh:
        fh.seek(pos)
        data = fh.read()
    return pos + len(data), data.decode("utf-8", "replace")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep the console clean
        pass

    def _json(self, obj, code=200):
        body = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        if parsed.path == "/":
            with open(os.path.join(HERE, "terminal.html"), "rb") as fh:
                body = fh.read()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        step = (qs.get("step") or [""])[0]
        if step not in STEPS:
            return self._json({"error": "unknown step"}, 400)
        if parsed.path == "/api/tail":
            pos = int((qs.get("pos") or ["0"])[0])
            new_pos, text = read_tail(step, pos)
            proc = PROCS.get(step)
            done = proc is not None and proc.poll() is not None
            return self._json({"pos": new_pos, "done": done, "text": text})
        if parsed.path == "/api/status":
            proc = PROCS.get(step)
            running = proc is not None and proc.poll() is None
            size = os.path.getsize(log_path(step)) if os.path.exists(log_path(step)) else 0
            return self._json({"running": running, "log_bytes": size})
        return self._json({"error": "not found"}, 404)

    def do_POST(self):
        parsed = urlparse(self.path)
        qs = parse_qs(parsed.query)
        if parsed.path != "/api/start":
            return self._json({"error": "not found"}, 404)
        step = (qs.get("step") or [""])[0]
        if step not in STEPS:
            return self._json({"error": "unknown step"}, 400)
        proc = PROCS.get(step)
        if proc is not None and proc.poll() is None:
            return self._json({"error": "step already running"}, 409)
        os.makedirs(LOGDIR, exist_ok=True)
        proc = subprocess.Popen(
            [os.path.join(HERE, "demo-step.sh"), step],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            start_new_session=True,
        )
        PROCS[step] = proc
        return self._json({"started": step, "pid": proc.pid})


if __name__ == "__main__":
    print(f"minionhelp video server on 127.0.0.1:{PORT}", flush=True)
    ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()

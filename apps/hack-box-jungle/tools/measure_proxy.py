"""Log every model request OpenMinion sends, without the API key.

python tools/measure_proxy.py runs/log.jsonl https://api.cortensor.app
"""

import json
import sys
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

LOG = open(sys.argv[1], "a", buffering=1, encoding="utf-8")
UPSTREAM = sys.argv[2].rstrip("/")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        started = time.time()
        request = urllib.request.Request(
            UPSTREAM + self.path, body,
            {
                "Content-Type": "application/json",
                "Authorization": self.headers.get("Authorization", ""),
                "User-Agent": "check-audit-measure",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=600) as reply:
                code, out = reply.status, reply.read()
        except urllib.error.HTTPError as exc:
            code, out = exc.code, exc.read()
        except OSError as exc:
            code, out = 504, json.dumps({"error": {"message": str(exc)}}).encode()
        LOG.write(json.dumps({
            "at": round(started), "seconds": round(time.time() - started, 1), "code": code,
            "request": json.loads(body), "reply": out.decode("utf-8", "replace"),
        }) + "\n")
        try:
            self.send_response(code)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(out)))
            self.end_headers()
            self.wfile.write(out)
        except BrokenPipeError:
            pass


ThreadingHTTPServer(("127.0.0.1", 8899), Handler).serve_forever()

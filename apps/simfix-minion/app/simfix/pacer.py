"""A tiny local forwarder that keeps free-tier model APIs from failing a run.

OpenMinion 0.1.26 retries a rate-limited call only twice (0 times for Cortensor), and a SimFix run
makes about 20 model requests of ~4k tokens each. Free tiers (Groq: 8k tokens/min) need spacing.
The pacer sits between OpenMinion and the provider: it spaces requests by `min_interval` seconds and,
on HTTP 429/503, waits (Retry-After if given) and retries, so the agent sees a slow answer instead
of an error. It forwards the request unchanged, including the Authorization header; it keeps nothing.

It also works on its own, for any OpenMinion agent (or other OpenAI-compatible client) on a free key:

    python -m simfix.pacer --upstream https://api.groq.com/openai/v1 --pace 30 --port 8787
    # then point the agent's base_url at http://127.0.0.1:8787
"""
from __future__ import annotations

import argparse
import sys
import threading
import time
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HOP = {"host", "content-length", "accept-encoding", "connection", "transfer-encoding"}


def start_pacer(upstream: str, min_interval: float = 0.0, max_wait: float = 900.0, log=sys.stderr, port: int = 0):
    upstream = upstream.rstrip("/")
    lock = threading.Lock()
    state = {"last": 0.0}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _forward(self, method):
            n = int(self.headers.get("Content-Length") or 0)
            body = self.rfile.read(n) if n else None
            headers = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
            waited, backoff = 0.0, 10.0
            with lock:  # one request at a time, spaced
                while True:
                    gap = state["last"] + min_interval - time.monotonic()
                    if gap > 0:
                        time.sleep(gap)
                    state["last"] = time.monotonic()
                    req = urllib.request.Request(upstream + self.path, data=body, headers=headers, method=method)
                    try:
                        with urllib.request.urlopen(req, timeout=180) as r:
                            status, rh, data = r.status, r.headers, r.read()
                        break
                    except urllib.error.HTTPError as e:
                        status, rh, data = e.code, e.headers, e.read()
                        if status not in (429, 503) or waited >= max_wait:
                            break
                        ra = rh.get("Retry-After")
                        try:
                            delay = float(ra) if ra else backoff
                        except ValueError:
                            delay = backoff
                        delay = min(max(delay, 1.0), 90.0)
                        print(f"[pace] provider said {status} (rate limit); waiting {delay:.0f}s and retrying",
                              file=log, flush=True)
                        time.sleep(delay)
                        waited += delay
                        backoff = min(backoff * 2, 60.0)
                    except urllib.error.URLError as e:
                        status, rh, data = 502, {}, f'{{"error": "pacer: {e.reason}"}}'.encode()
                        break
            self.send_response(status)
            for k, v in (rh.items() if hasattr(rh, "items") else []):
                if k.lower() not in HOP and k.lower() != "content-encoding":
                    self.send_header(k, v)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def do_POST(self):
            self._forward("POST")

        def do_GET(self):
            self._forward("GET")

    srv = ThreadingHTTPServer(("127.0.0.1", port), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, f"http://127.0.0.1:{srv.server_address[1]}"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(prog="python -m simfix.pacer",
                                 description="Local rate-limit pacer for OpenAI-compatible model APIs.")
    ap.add_argument("--upstream", required=True, help="provider base URL, e.g. https://api.groq.com/openai/v1")
    ap.add_argument("--pace", type=float, default=0.0, help="minimum seconds between requests (default 0)")
    ap.add_argument("--port", type=int, default=8787, help="local port (default 8787; 0 = any free port)")
    ap.add_argument("--max-wait", type=float, default=900.0, help="give up waiting out 429s after this many seconds")
    a = ap.parse_args(argv)
    srv, local = start_pacer(a.upstream, min_interval=a.pace, max_wait=a.max_wait, port=a.port)
    print(f"[pace] {local} -> {a.upstream.rstrip('/')}  (one request every {a.pace:g}s at most; Ctrl+C to stop)",
          flush=True)
    print(f"[pace] set your agent's base_url to {local}", flush=True)
    try:
        threading.Event().wait()
    except KeyboardInterrupt:
        pass
    finally:
        srv.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

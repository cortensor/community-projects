"""A local OpenAI-compatible forwarder for the investigator's model calls.

- keeps the call rate under the upstream's limit (the hackathon relay allows 30 requests/min per token),
- waits and retries on 429 instead of failing the turn,
- records every call (seconds, status, upstream request id, tokens) so each verdict carries its evidence,
  including Cortensor Portal request ids when the upstream is Portal.
"""
from __future__ import annotations

import json
import threading
import time
import urllib.error
import urllib.request
from collections import deque
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class RateWindow:
    """A sliding 60 s window shared by every Pacer that spends the same upstream token."""

    def __init__(self, rpm: int = 25):
        self.rpm = rpm
        self._times: deque[float] = deque()
        self._lock = threading.Lock()

    def wait_turn(self) -> None:
        while True:
            with self._lock:
                now = time.time()
                while self._times and now - self._times[0] > 60:
                    self._times.popleft()
                if len(self._times) < self.rpm:
                    self._times.append(now)
                    return
                wait = 60 - (now - self._times[0]) + 0.05
            time.sleep(max(0.05, wait))


class Pacer:
    def __init__(self, upstream: str, rpm: int = 25, retries_429: int = 4, api_key: str | None = None,
                 window: RateWindow | None = None):
        self.upstream = upstream.rstrip("/")
        # With api_key set, callers may send any bearer token: the real key is added here, so code running in a
        # sandbox can reach the model without ever holding the key.
        self.api_key = api_key
        self.window = window or RateWindow(rpm)
        self.retries_429 = retries_429
        self.calls: list[dict] = []
        self._lock = threading.Lock()
        self._server: ThreadingHTTPServer | None = None

    def _wait_turn(self) -> None:
        self.window.wait_turn()

    def forward(self, path: str, body: bytes, headers: dict) -> tuple[int, bytes, str]:
        url = self.upstream + (path[3:] if path.startswith("/v1") else path)
        for attempt in range(self.retries_429 + 1):
            self._wait_turn()
            t = time.time()
            status, out, rid = 0, b"", ""
            try:
                req = urllib.request.Request(url, data=body, headers=headers, method="POST")
                with urllib.request.urlopen(req, timeout=600) as r:
                    status, out, rid = r.status, r.read(), r.headers.get("x-request-id", "")
            except urllib.error.HTTPError as e:
                status, out, rid = e.code, e.read(), (e.headers.get("x-request-id", "") if e.headers else "")
            except Exception as e:  # noqa: BLE001
                status, out = 599, json.dumps({"error": {"message": str(e)}}).encode()
            rec = {"t": round(t, 2), "seconds": round(time.time() - t, 2), "status": status, "request_id": rid, "attempt": attempt}
            try:
                j = json.loads(body)
                rec["model"] = j.get("model")
                rec["purpose"] = _purpose(j)
                u = json.loads(out).get("usage") or {}
                rec["tokens"] = [u.get("prompt_tokens"), u.get("completion_tokens")]
            except Exception:  # noqa: BLE001
                pass
            with self._lock:
                self.calls.append(rec)
            if status != 429:
                return status, out, rid
            time.sleep(15 * (attempt + 1))
        return status, out, rid

    def start(self) -> str:
        pacer = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def do_POST(self):  # noqa: N802
                n = int(self.headers.get("content-length", 0))
                body = self.rfile.read(n)
                hdr = {k: v for k, v in self.headers.items() if k.lower() in ("authorization", "content-type", "accept")}
                if pacer.api_key:
                    hdr = {k: v for k, v in hdr.items() if k.lower() != "authorization"}
                    hdr["Authorization"] = f"Bearer {pacer.api_key}"
                status, out, rid = pacer.forward(self.path, body, hdr)
                self.send_response(status)
                self.send_header("content-type", "application/json")
                self.send_header("content-length", str(len(out)))
                if rid:
                    self.send_header("x-request-id", rid)
                self.end_headers()
                self.wfile.write(out)

            def log_message(self, *a):
                pass

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self._server.serve_forever, daemon=True).start()
        return f"http://127.0.0.1:{self._server.server_address[1]}/v1"

    def stop(self) -> None:
        if self._server:
            self._server.shutdown()
            self._server.server_close()


def _purpose(req: dict) -> str:
    """Name the OpenMinion pass a request belongs to, from its system prompt."""
    for m in req.get("messages", []):
        c = m.get("content")
        if m.get("role") != "system" or not isinstance(c, str) or c.startswith("Structured output contract"):
            continue
        if "freshness-routing classifier" in c:
            return "freshness"
        if "include exactly one task_update" in c:
            return "entry"
        if "confident_complete" in c:
            return "continue"
        if c.startswith("You have repeated an identical"):
            return "repeat_nudge"
        if c.startswith("[SYSTEM SAFETY]"):
            return "closure" if any(t.get("function", {}).get("name") == "submit_output" for t in req.get("tools", [])) else "final"
        return c[:40]
    return "other"

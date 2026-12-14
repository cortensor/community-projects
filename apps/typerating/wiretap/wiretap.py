"""Loopback recorder (and optional schema shim) between OpenMinion and an OpenAI-compatible model.

    python wiretap/wiretap.py --listen 8766 --upstream http://127.0.0.1:8765 --out runs/wire_stock.jsonl
    python wiretap/wiretap.py --listen 8767 --upstream http://127.0.0.1:8765 --out runs/wire_shim.jsonl --shim drop-question-quote

Point an OpenMinion connection's base_url at http://127.0.0.1:<listen>/v1.
`GET /__mark?tag=<trial id>` labels every later record until the next mark, so a
ride can count requests per user turn. Nothing leaves the machine unless
--upstream is a remote URL.
"""
from __future__ import annotations

import argparse
import copy
import json
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

_LOCK = threading.Lock()
_STATE = {"tag": None}


def drop_question_quote(payload: dict) -> tuple[dict, int]:
    """Remove the optional `question_quote` field from injected task_update schemas.

    Upstream issue openminion/openminion#927: the entry schema offers
    `question_quote` even when no clarification is pending, and a filled value
    fails the whole turn. Returns the new payload and how many fields were removed.
    """
    out = copy.deepcopy(payload)
    removed = 0
    for spec in out.get("tools") or []:
        params = (spec.get("function") or {}).get("parameters") or {}
        cond = (params.get("$defs") or {}).get("TaskCondition")
        if isinstance(cond, dict) and "question_quote" in (cond.get("properties") or {}):
            del cond["properties"]["question_quote"]
            removed += 1
    return out, removed


SHIMS = {"drop-question-quote": drop_question_quote}


def make_handler(upstream: str, out_path: str, shim: str | None):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def _send(self, status: int, data: bytes) -> None:
            self.send_response(status)
            self.send_header("content-type", "application/json")
            self.send_header("content-length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

        def _forward(self, method: str) -> None:
            if self.path.startswith("/__mark"):
                query = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
                _STATE["tag"] = (query.get("tag") or [None])[0]
                self._send(200, b'{"ok": true}')
                return
            length = int(self.headers.get("content-length") or 0)
            body = self.rfile.read(length) if length else None
            shim_removed = 0
            if body and shim:
                try:
                    payload, shim_removed = SHIMS[shim](json.loads(body))
                    body = json.dumps(payload).encode()
                except ValueError:
                    pass
            req = urllib.request.Request(upstream + self.path, data=body, method=method)
            req.add_header("content-type", self.headers.get("content-type", "application/json"))
            t0 = time.time()
            try:
                with urllib.request.urlopen(req, timeout=600) as resp:
                    status, data = resp.status, resp.read()
            except urllib.error.HTTPError as exc:
                status, data = exc.code, exc.read()
            except (urllib.error.URLError, TimeoutError) as exc:
                status, data = 502, json.dumps({"error": str(exc)}).encode()
            elapsed = round(time.time() - t0, 3)
            self._send(status, data)
            rec = {"ts": t0, "tag": _STATE["tag"], "method": method, "path": self.path,
                   "status": status, "elapsed_s": elapsed, "shim": shim, "shim_removed": shim_removed}
            for key, raw in (("request", body), ("response", data)):
                try:
                    rec[key] = json.loads(raw) if raw else None
                except ValueError:
                    rec[key] = raw.decode("utf-8", "replace")[:4000] if raw else None
            with _LOCK, open(out_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(rec, ensure_ascii=False) + "\n")

        def do_POST(self):
            self._forward("POST")

        def do_GET(self):
            self._forward("GET")

    return Handler


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--listen", type=int, default=8766)
    ap.add_argument("--upstream", default="http://127.0.0.1:8765")
    ap.add_argument("--out", default="runs/wire.jsonl")
    ap.add_argument("--shim", choices=sorted(SHIMS), default=None)
    a = ap.parse_args()
    ThreadingHTTPServer(("127.0.0.1", a.listen), make_handler(a.upstream.rstrip("/"), a.out, a.shim)).serve_forever()


if __name__ == "__main__":
    main()

"""The site: a static shell plus the recorded review, and one live run at a time.

GET  /                      the page (static, cached; works with no model at all)
GET  /data/...              numbers.json, report.json, items/<id>.json from the recorded run
POST /api/run/<item id>     start a live run of one example (409 while another run is going)
GET  /api/live/<run id>     its events so far
GET  /api/health

A live run executes the example in a fresh sandbox, and if it fails, runs the rules and then the
OpenMinion investigator, exactly as the recorded review did. Model calls go through the capped relay
via a local pacer; the sandbox gets a local URL and a dummy key. When the relay says the cap is spent
(402), the run says so and the page keeps showing the recorded result.
"""
from __future__ import annotations

import json
import os
import re
import threading
import time
import uuid
from collections import defaultdict
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
WEB = Path(os.environ.get("DOCSRUN_WEB", ROOT / "web"))
DATA = WEB / "data"
CORPUS = Path(os.environ.get("DOCSRUN_CORPUS", ROOT / "corpus"))
VENV_BIN = Path(os.environ.get("DOCSRUN_VENV_BIN", "/opt/venv/bin"))
AGENT_HOME = Path(os.environ.get("DOCSRUN_AGENT_HOME", "/tmp/docsrun-agent"))
LIVE_PER_DAY = int(os.environ.get("DOCSRUN_LIVE_PER_DAY", "60"))
TYPES = {".html": "text/html; charset=utf-8", ".js": "text/javascript", ".css": "text/css", ".json": "application/json",
         ".woff2": "font/woff2", ".svg": "image/svg+xml", ".png": "image/png", ".ico": "image/x-icon", ".txt": "text/plain", ".mp4": "video/mp4"}


class Live:
    """One live run at a time, a daily ceiling, and the event log of each run."""

    def __init__(self):
        self.lock = threading.Lock()
        self.current: str | None = None
        self.runs: dict[str, dict] = {}
        self.day = time.strftime("%Y-%m-%d", time.gmtime())
        self.count = 0
        self._items = None
        self._pacers = None

    def items(self):
        if self._items is None:
            from .extract import Item
            raw = json.loads((DATA / "items.json").read_text())
            self._items = {d["id"]: Item(**d) for d in raw}
        return self._items

    def start(self, item_id: str) -> tuple[int, dict]:
        items = self.items()
        if item_id not in items:
            return 404, {"error": "No such example."}
        with self.lock:
            today = time.strftime("%Y-%m-%d", time.gmtime())
            if today != self.day:
                self.day, self.count = today, 0
            if self.current and not self.runs[self.current]["done"]:
                r = self.runs[self.current]
                return 409, {"error": "Another live run is going. Try again in a minute.", "busy_with": r["item"],
                             "started": r["started"]}
            if self.count >= LIVE_PER_DAY:
                return 429, {"error": f"Today's {LIVE_PER_DAY} live runs are used up. The recorded run is shown instead."}
            self.count += 1
            rid = uuid.uuid4().hex[:10]
            self.runs[rid] = {"id": rid, "item": item_id, "started": time.time(), "events": [], "done": False}
            self.current = rid
        threading.Thread(target=self._run, args=(rid, items[item_id]), daemon=True).start()
        return 202, {"run": rid}

    def _emit(self, rid: str, ev: dict) -> None:
        ev = {"t": round(time.time() - self.runs[rid]["started"], 1), **ev}
        self.runs[rid]["events"].append(ev)

    def _endpoints(self):
        if self._pacers is None:
            from .pacer import Pacer, RateWindow
            from .sandbox import ModelEndpoint
            up = ModelEndpoint.from_env()
            if not up:
                raise RuntimeError("no model endpoint configured")
            window = RateWindow(int(os.environ.get("DOCSRUN_RPM", "25")))
            agent = Pacer(up.base_url, api_key=up.api_key, window=window)
            sandbox = Pacer(up.base_url, api_key=up.api_key, window=window)
            self._pacers = (agent, ModelEndpoint(agent.start(), up.model, "docsrun-agent", up.label),
                            sandbox, ModelEndpoint(sandbox.start(), up.model, "docsrun-sandbox", up.label))
        return self._pacers

    def _run(self, rid: str, item) -> None:
        from . import agent_home
        from .baseline import page_needs_seed, run_item
        from .investigate import investigate
        from .review import site_packages
        from .sandbox import PageSandbox
        from .triage import needs_tty_check, triage, tty_check

        try:
            agent_p, agent_ep, sb_p, sb_ep = self._endpoints()
            page_items = [i for i in self.items().values() if i.page == item.page]
            self._emit(rid, {"type": "sandbox", "text": "Fresh sandbox: clean HOME, openminion 0.1.25, the docs tree as working directory."})
            with PageSandbox(CORPUS, VENV_BIN, sb_ep, seed=page_needs_seed(page_items)) as sb:
                n0 = len(sb_p.calls)
                run = run_item(sb, item)
                run["model_calls"] = sb_p.calls[n0:]
                self._emit(rid, {"type": "run", "run": run})
                if run["ok"]:
                    self._emit(rid, {"type": "done", "text": "Ran as written."})
                    return
                if needs_tty_check(item, run):
                    self._emit(rid, {"type": "sandbox", "text": "It printed only its usage text: running it again in a pseudo-terminal."})
                    run["tty_run"] = tty_check(sb, item)
                    t = run["tty_run"]
                    self._emit(rid, {"type": "sandbox", "text": "Pseudo-terminal run: " + ("still waiting for input when stopped." if t.get("timed_out") else f"exit {t.get('exit_code')}.")})
                rule = triage(item, run)
                if rule:
                    self._emit(rid, {"type": "verdict", "verdict": rule})
                    self._emit(rid, {"type": "done", "text": "Explained by a rule; no model needed."})
                    return
                if any(c.get("status") == 402 for c in sb_p.calls[n0:]):
                    self._emit(rid, {"type": "cap", "text": "The live budget for model calls is spent."})
                    return
                cfg = agent_home.prepare(AGENT_HOME, agent_ep)
                self._emit(rid, {"type": "agent", "text": "OpenMinion agent investigating."})
                n1 = len(agent_p.calls)
                res = investigate(sb, item, run, site_packages(), cfg,
                                  on_event=lambda e: self._emit(rid, {"type": "trace", "trace": e}))
                res["model_calls"] = agent_p.calls[n1:]
                if any(c.get("status") == 402 for c in res["model_calls"]):
                    self._emit(rid, {"type": "cap", "text": "The live budget for model calls is spent."})
                self._emit(rid, {"type": "agent_result", "agent": res})
                self._emit(rid, {"type": "done", "text": "Investigation finished."})
        except Exception as exc:  # noqa: BLE001
            self._emit(rid, {"type": "error", "text": f"{type(exc).__name__}: {str(exc)[:300]}"})
        finally:
            self.runs[rid]["done"] = True
            # keep the last 50 runs only
            for old in list(self.runs)[:-50]:
                self.runs.pop(old, None)

    def get(self, rid: str, since: int) -> tuple[int, dict]:
        r = self.runs.get(rid)
        if not r:
            return 404, {"error": "Unknown run (the machine may have restarted)."}
        return 200, {"id": rid, "item": r["item"], "done": r["done"], "events": r["events"][since:], "next": len(r["events"])}


LIVE = Live()
HITS: dict[str, list[float]] = defaultdict(list)


class Handler(BaseHTTPRequestHandler):
    server_version = "docsrun"

    def _send(self, code: int, body: bytes, ctype: str, cache: str = "no-store", headers: dict | None = None) -> None:
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.send_header("content-type", ctype)
        self.send_header("content-length", str(len(body)))
        self.send_header("cache-control", cache)
        self.send_header("x-content-type-options", "nosniff")
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def _json(self, code: int, obj: dict) -> None:
        self._send(code, json.dumps(obj).encode(), "application/json")

    def do_HEAD(self):  # noqa: N802
        self.do_GET()

    def do_GET(self):  # noqa: N802
        path = self.path.split("?")[0]
        if path == "/api/health":
            return self._json(200, {"ok": True})
        m = re.fullmatch(r"/api/live/([a-f0-9]{10})", path)
        if m:
            q = re.search(r"since=(\d+)", self.path)
            return self._json(*LIVE.get(m.group(1), int(q.group(1)) if q else 0))
        if path in ("/", "/index.html"):
            path = "/index.html"
        if path == "/video":
            path = "/video.mp4"
        f = (WEB / path.lstrip("/")).resolve()
        if not str(f).startswith(str(WEB.resolve())) or not f.is_file():
            return self._send(404, b"not found", "text/plain")
        cache = "public, max-age=31536000, immutable" if f.suffix == ".woff2" else "public, max-age=60"
        data, ctype = f.read_bytes(), TYPES.get(f.suffix, "application/octet-stream")
        rng = re.fullmatch(r"bytes=(\d*)-(\d*)", self.headers.get("range") or "")
        if rng and (rng.group(1) or rng.group(2)):  # byte ranges, so the demo video can be played and seeked
            n = len(data)
            start, end = (int(rng.group(1)), int(rng.group(2) or n - 1)) if rng.group(1) else (max(0, n - int(rng.group(2))), n - 1)
            end = min(end, n - 1)
            if start >= n or start > end:
                return self._send(416, b"", ctype, cache, {"content-range": f"bytes */{n}"})
            return self._send(206, data[start:end + 1], ctype, cache, {"content-range": f"bytes {start}-{end}/{n}", "accept-ranges": "bytes"})
        self._send(200, data, ctype, cache, {"accept-ranges": "bytes"})

    def do_POST(self):  # noqa: N802
        m = re.fullmatch(r"/api/run/([a-f0-9]{10})", self.path.split("?")[0])
        if not m:
            return self._json(404, {"error": "not found"})
        ip = self.headers.get("fly-client-ip") or self.client_address[0]
        now = time.time()
        HITS[ip] = [t for t in HITS[ip] if now - t < 3600]
        if len(HITS[ip]) >= 10:
            return self._json(429, {"error": "Ten live runs an hour per visitor. Try again later."})
        code, body = LIVE.start(m.group(1))
        if code == 202:  # only runs that started count toward the hourly limit
            HITS[ip].append(now)
        self._json(code, body)

    def log_message(self, fmt, *args):
        if "/api/" in (args[0] if args else ""):
            super().log_message(fmt, *args)


def main() -> None:
    port = int(os.environ.get("PORT", "8080"))
    srv = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    srv.daemon_threads = True
    print(f"docsrun site on :{port}", flush=True)
    srv.serve_forever()


if __name__ == "__main__":
    main()

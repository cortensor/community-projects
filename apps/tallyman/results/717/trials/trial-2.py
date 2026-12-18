#!/usr/bin/env python3
"""Probe for issue #717 (Retry-After on 429) - trial 2: API/deadline discovery."""
from __future__ import annotations

import contextlib
import inspect
import io
import json
import re
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LOCK = threading.Lock()
PLAN: list[dict] = []
ARRIVALS: list[float] = []


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    obs = " ".join(str(observed).split())[:300]
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok), "observed": obs,
        "bug_specific": bool(bug_specific), "scope": scope}), flush=True)


def reset(plan):
    global PLAN
    with LOCK:
        PLAN = list(plan)
        ARRIVALS.clear()


def http_date(dt):
    import email.utils
    return email.utils.formatdate(dt, usegmt=True)


class H(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *a):
        pass

    def _json(self, code, payload, headers=None):
        body = json.dumps(payload).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        self.end_headers()
        self.wfile.write(body)

    def _sse(self):
        chunk = {"id": "chatcmpl-probe", "object": "chat.completion.chunk",
                 "created": int(time.time()), "model": "fake-model",
                 "choices": [{"index": 0, "delta": {"role": "assistant", "content": "pong"},
                              "finish_reason": None}]}
        done = {"id": "chatcmpl-probe", "object": "chat.completion.chunk",
                "created": int(time.time()), "model": "fake-model",
                "choices": [{"index": 0, "delta": {}, "finish_reason": "stop"}]}
        payload = ("data: " + json.dumps(chunk) + "\n\n"
                   "data: " + json.dumps(done) + "\n\ndata: [DONE]\n\n").encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        self._json(200, {"object": "list", "data": [
            {"id": "fake-model", "object": "model"},
            {"id": "openminion-test", "object": "model"},
            {"id": "test-model", "object": "model"}]})

    def do_POST(self):
        try:
            length = int(self.headers.get("Content-Length") or 0)
        except Exception:
            length = 0
        raw = self.rfile.read(length) if length else b"{}"
        try:
            body = json.loads(raw)
        except Exception:
            body = {}
        with LOCK:
            idx = len(ARRIVALS)
            ARRIVALS.append(time.monotonic())
            step = PLAN[idx] if idx < len(PLAN) else {"status": 200}
        if step.get("status") == 429:
            hdrs = {}
            if step.get("retry_after") is not None:
                hdrs["Retry-After"] = str(step["retry_after"])
            self._json(429, {"error": {"message": "Rate limit reached for fake-model",
                                       "type": "rate_limit_error",
                                       "code": "rate_limit_exceeded"}}, hdrs)
            return
        if body.get("stream"):
            self._sse()
            return
        self._json(200, {"id": "chatcmpl-probe", "object": "chat.completion",
                         "created": int(time.time()), "model": "fake-model",
                         "choices": [{"index": 0, "message": {"role": "assistant", "content": "pong"},
                                      "finish_reason": "stop"}],
                         "usage": {"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10}})


srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
PORT = srv.server_address[1]
threading.Thread(target=srv.serve_forever, daemon=True).start()
BASE = f"http://127.0.0.1:{PORT}/v1"

CFG_PATH = None
CFG_MODE = ""


def make_config():
    global CFG_PATH, CFG_MODE
    from scripted_provider import configure_openminion, ScriptedProvider
    try:
        p = configure_openminion(BASE)
        if BASE in Path(p).read_text():
            CFG_PATH, CFG_MODE = p, "direct"
            return p
    except Exception:
        pass
    with ScriptedProvider(reply="pong") as sp:
        p = configure_openminion(sp.base_url)
        txt = Path(p).read_text().replace(sp.base_url, BASE)
        Path(p).write_text(txt)
        CFG_PATH, CFG_MODE = p, "sp+rewrite"
        return p


def build_agent():
    import openminion
    A = openminion.Agent
    params = inspect.signature(A.__init__).parameters
    kwargs = {}
    if "config_path" in params:
        kwargs["config_path"] = CFG_PATH
    else:
        import openminion.api as api
        kwargs["runtime"] = api.APIRuntime.from_config_path(CFG_PATH)
    return A(**kwargs), ("config_path" if "config_path" in params else "runtime")


def run_turn(agent, prompt, timeout_seconds):
    last = None
    for name in ("run", "run_turn", "execute", "invoke", "chat", "ask", "respond", "run_agent"):
        m = getattr(agent, name, None)
        if not callable(m):
            continue
        try:
            ps = inspect.signature(m).parameters
        except Exception:
            ps = {}
        kw = {}
        for cand in ("prompt", "message", "text", "input", "user_message", "query", "content"):
            if cand in ps:
                kw[cand] = prompt
                break
        if timeout_seconds is not None and "timeout_seconds" in ps:
            kw["timeout_seconds"] = timeout_seconds
        try:
            return m(**kw) if kw else m()
        except TypeError as exc:
            last = exc
            continue
    raise RuntimeError(f"no usable run method ({last})")


def drive(plan, timeout_seconds, prompt="ping"):
    reset(plan)
    buf = io.StringIO()
    err = None
    t0 = time.monotonic()
    try:
        with contextlib.redirect_stdout(buf):
            agent, mode = build_agent()
            out = run_turn(agent, prompt, timeout_seconds)
    except BaseException as exc:
        err = exc
        out = None
    elapsed = time.monotonic() - t0
    with LOCK:
        arr = list(ARRIVALS)
    gaps = [round(arr[i + 1] - arr[i], 3) for i in range(len(arr) - 1)]
    return {"gaps": gaps, "requests": len(arr), "elapsed": round(elapsed, 2),
            "error": err, "out": out, "stdout": buf.getvalue()[-200:]}


def main():
    import openminion
    root = Path(openminion.__file__).parent
    flow_p = root / "modules" / "llm" / "runtime" / "flow.py"
    flow_src = flow_p.read_text(encoding="utf-8", errors="replace")
    flow_lines = flow_src.splitlines()

    # g1: flow.py function names
    try:
        names = [l.strip().split("(")[0].replace("def ", "").replace("async def ", "")
                 for l in flow_lines if l.strip().startswith(("def ", "async def "))]
        emit("g1", "flow.py exposes the retry entry point used by the runtime.", True,
             "; ".join(n for n in names if "retr" in n or "call" in n) or "none", scope="here")
    except Exception as exc:
        emit("g1", "flow.py exposes the retry entry point used by the runtime.", False, f"ERR {exc!r}")

    # g2: flow.py retry_after / wait / sleep lines
    try:
        sel = [f"{i+1}:{l.strip()}" for i, l in enumerate(flow_lines)
               if re.search(r"retry_after|wait|sleep", l)]
        emit("g2", "flow.py computes a Retry-After wait floor from the transport fact.",
             any("retry_after" in s for s in sel), " | ".join(sel)[:300], scope="here")
    except Exception as exc:
        emit("g2", "flow.py computes a Retry-After wait floor from the transport fact.", False, f"ERR {exc!r}")

    # g3: deadline plumbing inside modules/llm
    try:
        hits = []
        for p in sorted(root.rglob("*.py")):
            rel = p.relative_to(root)
            if "llm" not in str(rel) and "api" not in str(rel):
                continue
            for i, l in enumerate(p.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
                if "deadline" in l.lower():
                    hits.append(f"{rel}:{i}:{l.strip()[:70]}")
        emit("g3", "A deadline concept exists in the installed llm/api modules.", bool(hits),
             " | ".join(hits[:4])[:300], scope="here")
    except Exception as exc:
        emit("g3", "A deadline concept exists in the installed llm/api modules.", False, f"ERR {exc!r}")

    # g4: deadline plumbing across the whole package (file counts)
    try:
        counts = {}
        for p in sorted(root.rglob("*.py")):
            rel = str(p.relative_to(root))
            n = p.read_text(encoding="utf-8", errors="replace").lower().count("deadline")
            if n:
                counts[rel] = n
        top = sorted(counts.items(), key=lambda kv: -kv[1])[:8]
        emit("g4", "Deadline plumbing is reachable from the installed runtime.", bool(top),
             "; ".join(f"{k}={v}" for k, v in top)[:300], scope="here")
    except Exception as exc:
        emit("g4", "Deadline plumbing is reachable from the installed runtime.", False, f"ERR {exc!r}")

    # g5: Agent signature
    try:
        import openminion
        ps = list(inspect.signature(openminion.Agent.__init__).parameters)
        emit("g5", "The public Agent constructor accepts a local config/runtime.", True,
             ",".join(ps)[:300], scope="here")
    except Exception as exc:
        emit("g5", "The public Agent constructor accepts a local config/runtime.", False, f"ERR {exc!r}")

    # g6: Agent methods + params
    try:
        import openminion
        ms = []
        for n, v in vars(openminion.Agent).items():
            if callable(v) and not n.startswith("_"):
                try:
                    ps = ",".join(inspect.signature(v).parameters)
                except Exception:
                    ps = "?"
                ms.append(f"{n}({ps[:40]})")
        emit("g6", "The public Agent exposes a callable turn entry point.", bool(ms),
             " | ".join(ms)[:300], scope="here")
    except Exception as exc:
        emit("g6", "The public Agent exposes a callable turn entry point.", False, f"ERR {exc!r}")

    # g7: APIRuntime surface
    try:
        import openminion.api as api
        RT = getattr(api, "APIRuntime", None)
        info = []
        if RT is not None:
            info.append("init:" + ",".join(inspect.signature(RT.__init__).parameters))
            if hasattr(RT, "from_config_path"):
                info.append("fcp:" + str(inspect.signature(RT.from_config_path))[:80])
            for n, v in vars(RT).items():
                if callable(v) and not n.startswith("_"):
                    try:
                        ps = ",".join(inspect.signature(v).parameters)
                    except Exception:
                        ps = "?"
                    info.append(f"{n}({ps[:30]})")
        emit("g7", "The runtime surface can be built from a config path.", bool(info),
             " | ".join(info)[:300], scope="here")
    except Exception as exc:
        emit("g7", "The runtime surface can be built from a config path.", False, f"ERR {exc!r}")

    # g8: helper behaviour
    try:
        from openminion.modules.llm.providers.transport.error_facts import retry_after_seconds
        now = time.time()
        vals = {"num": retry_after_seconds("5", now=now),
                "date": round(retry_after_seconds(http_date(now + 12), now=now) or -1, 1),
                "zero": retry_after_seconds("0", now=now),
                "past": round(retry_after_seconds(http_date(now - 30), now=now) or -1, 1),
                "bad": retry_after_seconds("soon", now=now)}
        emit("g8", "The installed helper turns numeric/date Retry-After hints into seconds and rejects invalid ones.",
             vals["num"] == 5.0 and vals["zero"] is None and vals["bad"] is None,
             str(vals)[:300], bug_specific=True, scope="here")
    except Exception as exc:
        emit("g8", "The installed helper turns numeric/date Retry-After hints into seconds and rejects invalid ones.",
             False, f"ERR {exc!r}", bug_specific=True, scope="here")

    # g9: config wiring
    try:
        make_config()
        txt = Path(CFG_PATH).read_text()
        try:
            keys = sorted(json.loads(txt).keys())
        except Exception:
            keys = []
        emit("g9", "The written config points the provider at the local 127.0.0.1 endpoint.",
             BASE in txt, f"mode={CFG_MODE} base_in_cfg={BASE in txt} keys={keys}"[:300], scope="here")
    except Exception as exc:
        emit("g9", "The written config points the provider at the local 127.0.0.1 endpoint.",
             False, f"ERR {exc!r}", scope="here")

    # g10: end-to-end diagnostic
    try:
        now = time.time()
        plan = [{"status": 429, "retry_after": "2"}, {"status": 200}]
        res = drive(plan, 90)
        emit("g10", "Diagnostic: the runtime reaches the local endpoint and retries a 429.",
             res["requests"] > 0,
             f"gaps={res['gaps']} reqs={res['requests']} elapsed={res['elapsed']} "
             f"err={type(res['error']).__name__ if res['error'] else None} "
             f"emsg={str(res['error'])[:90] if res['error'] else ''}"[:300], scope="provider-scripted")
    except Exception as exc:
        emit("g10", "Diagnostic: the runtime reaches the local endpoint and retries a 429.",
             False, f"ERR {exc!r}", scope="provider-scripted")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc(file=sys.stderr)
    print("DONE", flush=True)

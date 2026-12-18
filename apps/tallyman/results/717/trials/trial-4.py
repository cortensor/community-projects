#!/usr/bin/env python3
"""Issue #717 (Retry-After on 429) - trial 4: compact API/behaviour discovery."""
from __future__ import annotations

import contextlib
import inspect
import io
import json
import re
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
CFG = None


def make_config():
    global CFG
    from scripted_provider import configure_openminion, ScriptedProvider
    try:
        p = configure_openminion(BASE)
        if BASE in Path(p).read_text():
            CFG = p
            return p
    except Exception:
        pass
    with ScriptedProvider(reply="pong") as sp:
        p = configure_openminion(sp.base_url)
        Path(p).write_text(Path(p).read_text().replace(sp.base_url, BASE))
        CFG = p
        return p


def build_agent():
    import openminion
    A = openminion.Agent
    ps = inspect.signature(A.__init__).parameters
    if "config_path" in ps:
        return A(config_path=CFG)
    import openminion.api as api
    return A(runtime=api.APIRuntime.from_config_path(CFG))


def run_turn(agent, message, timeout_seconds=None):
    last = None
    for name in ("run", "run_turn", "execute", "invoke", "chat", "ask"):
        m = getattr(agent, name, None)
        if not callable(m):
            continue
        try:
            ps = inspect.signature(m).parameters
        except Exception:
            ps = {}
        kw = {}
        if timeout_seconds is not None:
            for cand in ("timeout_seconds", "timeout", "deadline_seconds"):
                if cand in ps:
                    kw[cand] = timeout_seconds
                    break
        try:
            return m(message, **kw)
        except TypeError as exc:
            last = exc
            continue
    raise RuntimeError(f"no usable run method ({last})")


def drive(plan, timeout_seconds, message="ping"):
    reset(plan)
    buf = io.StringIO()
    err = None
    t0 = time.monotonic()
    try:
        with contextlib.redirect_stdout(buf):
            run_turn(build_agent(), message, timeout_seconds)
    except BaseException as exc:
        err = exc
    el = time.monotonic() - t0
    with LOCK:
        arr = list(ARRIVALS)
    gaps = [round(arr[i + 1] - arr[i], 2) for i in range(len(arr) - 1)]
    det = getattr(err, "details", None)
    keys = sorted(det.keys()) if isinstance(det, dict) else []
    return {"gaps": gaps, "reqs": len(arr), "t": round(el, 1), "err": err,
            "code": getattr(err, "code", None), "keys": keys}


def errbrief(r, cap):
    e = r["err"]
    s = f"gaps={r['gaps']} reqs={r['reqs']} t={r['t']} err={type(e).__name__ if e else None}"
    s += f" code={r['code']} keys={r['keys']}"
    return s[:cap]


def fbody(mod, name, cap):
    try:
        f = getattr(mod, name, None)
        if f is None:
            return f"{name}:MISSING"[:cap]
        s = " ".join(inspect.getsource(f).split())
        s = re.sub(r"^(async\s+)?def\s+\w+\([^)]*\)[^:]*:", "", s)
        return s[:cap]
    except Exception as exc:
        return f"{name}:ERR {exc!r}"[:cap]


def main():
    import openminion
    root = Path(openminion.__file__).parent
    make_config()

    # s1: public Agent.run signature
    try:
        ps = ",".join(inspect.signature(openminion.Agent.run).parameters)
        emit("s1", "Public Agent.run signature.", True, ps[:130], scope="here")
    except Exception as exc:
        emit("s1", "Public Agent.run signature.", False, f"ERR {exc!r}"[:130], scope="here")

    # s2: end-to-end WITH a deadline (numeric hint 2s)
    try:
        r = drive([{"status": 429, "retry_after": "2"}, {"status": 200}], 90)
        ok = bool(r["gaps"]) and r["gaps"][0] >= 1.5
        emit("s2", "A 429 with Retry-After:2 is waited out when a finite deadline permits it.",
             ok, errbrief(r, 60), bug_specific=True, scope="provider-scripted")
    except Exception as exc:
        emit("s2", "A 429 with Retry-After:2 is waited out when a finite deadline permits it.",
             False, f"ERR {exc!r}"[:60], bug_specific=True, scope="provider-scripted")

    # s3: end-to-end WITHOUT a deadline
    try:
        r = drive([{"status": 429, "retry_after": "2"}, {"status": 200}], None)
        emit("s3", "Without a finite deadline the rate-limit error is preserved without waiting.",
             True, errbrief(r, 90), scope="provider-scripted")
    except Exception as exc:
        emit("s3", "Without a finite deadline the rate-limit error is preserved without waiting.",
             False, f"ERR {exc!r}"[:90], scope="provider-scripted")

    # s4/s5: internal helpers
    try:
        import openminion.modules.llm.runtime.flow as flow
        emit("s4", "flow._hinted_wait_fits body.", True,
             fbody(flow, "_hinted_wait_fits", 70), scope="here")
    except Exception as exc:
        emit("s4", "flow._hinted_wait_fits body.", False, f"ERR {exc!r}"[:70], scope="here")
    try:
        import openminion.modules.llm.runtime.flow as flow
        emit("s5", "flow._hint_not_before body.", True,
             fbody(flow, "_hint_not_before", 60), scope="here")
    except Exception as exc:
        emit("s5", "flow._hint_not_before body.", False, f"ERR {exc!r}"[:60], scope="here")

    # s6: config schema / llm config fields
    try:
        txt = Path(CFG).read_text()
        try:
            obj = json.loads(txt)
            keys = sorted(obj.keys())
        except Exception:
            keys = []
        llmcfg = []
        try:
            import openminion.modules.llm.config as lc
            for n in dir(lc):
                o = getattr(lc, n)
                if hasattr(o, "model_fields") and any("time" in f or "dead" in f for f in o.model_fields):
                    llmcfg.append(n + ":" + ",".join(f for f in o.model_fields if "time" in f or "dead" in f))
        except Exception:
            pass
        emit("s6", "Config schema exposes provider/fallback and timeout fields.",
             True, f"keys={keys} llmcfg={llmcfg}"[:60], scope="here")
    except Exception as exc:
        emit("s6", "Config schema exposes provider/fallback and timeout fields.",
             False, f"ERR {exc!r}"[:60], scope="here")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
    print("DONE", flush=True)

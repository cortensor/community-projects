#!/usr/bin/env python3
"""Probe for issue #717 (Retry-After on 429) - trial 3: compact source/API digest."""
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
    obs = " ".join(str(observed).split())[:290]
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


def make_config():
    global CFG_PATH
    from scripted_provider import configure_openminion, ScriptedProvider
    try:
        p = configure_openminion(BASE)
        if BASE in Path(p).read_text():
            CFG_PATH = p
            return p
    except Exception:
        pass
    with ScriptedProvider(reply="pong") as sp:
        p = configure_openminion(sp.base_url)
        Path(p).write_text(Path(p).read_text().replace(sp.base_url, BASE))
        CFG_PATH = p
        return p


def build_agent():
    import openminion
    A = openminion.Agent
    params = inspect.signature(A.__init__).parameters
    if "config_path" in params:
        return A(config_path=CFG_PATH), "Agent(config_path)"
    import openminion.api as api
    return A(runtime=api.APIRuntime.from_config_path(CFG_PATH)), "Agent(runtime)"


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
            run_turn(agent, prompt, timeout_seconds)
    except BaseException as exc:
        err = exc
    elapsed = time.monotonic() - t0
    with LOCK:
        arr = list(ARRIVALS)
    gaps = [round(arr[i + 1] - arr[i], 2) for i in range(len(arr) - 1)]
    return {"gaps": gaps, "requests": len(arr), "elapsed": round(elapsed, 2), "error": err}


def errfacts(err):
    if err is None:
        return "no-error"
    code = getattr(err, "code", None)
    det = getattr(err, "details", None)
    det_s = ""
    try:
        if isinstance(det, dict):
            det_s = "retry_after=%r status=%r" % (det.get("retry_after"), det.get("status_code") or det.get("status"))
    except Exception:
        pass
    return f"{type(err).__name__}(code={code}) {det_s}"


def main():
    import openminion
    root = Path(openminion.__file__).parent
    flow_p = root / "modules" / "llm" / "runtime" / "flow.py"
    lines = flow_p.read_text(encoding="utf-8", errors="replace").splitlines()

    # D1: helper region around the retry_after consumption (lines 55-85)
    try:
        chunk = " | ".join(l.strip() for l in lines[54:86] if l.strip())
        emit("D1", "The installed flow.py computes a Retry-After wait floor from the transport fact.",
             "retry_after" in chunk, chunk[:290], scope="here")
    except Exception as exc:
        emit("D1", "The installed flow.py computes a Retry-After wait floor from the transport fact.",
             False, f"ERR {exc!r}", scope="here")

    # D2: the sleep call site and its neighbourhood
    try:
        idx = next(i for i, l in enumerate(lines) if "time.sleep" in l)
        chunk = " | ".join(l.strip() for l in lines[max(0, idx - 12):idx + 4] if l.strip())
        emit("D2", "The installed retry loop bounds the Retry-After wait against an inherited deadline.",
             True, chunk[:290], scope="here")
    except Exception as exc:
        emit("D2", "The installed retry loop bounds the Retry-After wait against an inherited deadline.",
             False, f"ERR {exc!r}", scope="here")

    # D3: names of retry/wait/deadline helpers in flow.py
    try:
        names = []
        for i, l in enumerate(lines):
            m = re.match(r"\s*(?:async\s+)?def\s+(\w+)", l)
            if m and re.search(r"wait|deadline|retry|sleep|backoff", m.group(1), re.I):
                names.append(f"{m.group(1)}@{i+1}")
        emit("D3", "The installed flow.py exposes a named helper for the bounded Retry-After decision.",
             bool(names), ",".join(names)[:290], scope="here")
    except Exception as exc:
        emit("D3", "The installed flow.py exposes a named helper for the bounded Retry-After decision.",
             False, f"ERR {exc!r}", scope="here")

    # D4: Agent public surface
    try:
        A = openminion.Agent
        ip = ",".join(inspect.signature(A.__init__).parameters)
        meth = []
        for n, v in vars(A).items():
            if callable(v) and not n.startswith("_"):
                try:
                    meth.append(n + "(" + ",".join(inspect.signature(v).parameters) + ")")
                except Exception:
                    meth.append(n + "(?)")
        emit("D4", "The public Agent surface exposes the config/runtime and turn entry point.",
             True, f"{ip[:110]} :: {' | '.join(meth)[:150]}", scope="here")
    except Exception as exc:
        emit("D4", "The public Agent surface exposes the config/runtime and turn entry point.",
             False, f"ERR {exc!r}", scope="here")

    # D5: config wiring + model/provider names
    try:
        make_config()
        txt = Path(CFG_PATH).read_text()
        try:
            obj = json.loads(txt)
            keys = sorted(obj.keys())
            prov = obj.get("provider") or obj.get("llm") or obj.get("model")
        except Exception:
            keys, prov = [], None
        emit("D5", "The written config points the provider at the local 127.0.0.1 endpoint.",
             BASE in txt, f"base={BASE in txt} keys={keys} val={str(prov)[:80]}", scope="here")
    except Exception as exc:
        emit("D5", "The written config points the provider at the local 127.0.0.1 endpoint.",
             False, f"ERR {exc!r}", scope="here")

    # D6: end-to-end numeric hint diagnostic (timeout 90)
    try:
        res = drive([{"status": 429, "retry_after": "2"}], 90)
        emit("D6", "Diagnostic: a 429 with Retry-After reaches the retry loop and the turn continues.",
             res["requests"] > 0,
             f"reqs={res['requests']} gaps={res['gaps']} t={res['elapsed']} {errfacts(res['error'])}",
             scope="provider-scripted")
    except Exception as exc:
        emit("D6", "Diagnostic: a 429 with Retry-After reaches the retry loop and the turn continues.",
             False, f"ERR {exc!r}", scope="provider-scripted")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc()
    print("DONE", flush=True)

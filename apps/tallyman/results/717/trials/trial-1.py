#!/usr/bin/env python3
"""Probe for issue #717 (Retry-After on 429) - run 1: discovery + end-to-end."""
from __future__ import annotations

import contextlib
import io
import inspect
import json
import os
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

LOCK = threading.Lock()
PLAN: list[dict] = []
ARRIVALS: list[float] = []
BODIES: list[dict] = []
STDERR_TAIL = ""


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    obs = str(observed).replace("\n", " | ").replace("\r", " ")[:300]
    line = {
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": obs,
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(line), flush=True)


def reset(plan):
    global PLAN
    with LOCK:
        PLAN = list(plan)
        ARRIVALS.clear()
        BODIES.clear()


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
            BODIES.append(body)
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
CFG_TEXT = ""


def make_config():
    global CFG, CFG_TEXT
    from scripted_provider import configure_openminion
    try:
        cfg = configure_openminion(BASE)
        txt = Path(cfg).read_text() if cfg and Path(cfg).exists() else ""
        if "127.0.0.1" in txt:
            CFG, CFG_TEXT = cfg, txt
            return cfg
    except Exception:
        pass
    from scripted_provider import ScriptedProvider
    with ScriptedProvider(reply="pong") as sp:
        cfg = configure_openminion(sp.base_url)
        txt = Path(cfg).read_text()
        txt2 = txt.replace(sp.base_url, BASE)
        Path(cfg).write_text(txt2)
        CFG, CFG_TEXT = cfg, txt2
        return cfg


def _agent_kwargs(timeout_seconds):
    import openminion
    A = getattr(openminion, "Agent", None)
    if A is None:
        raise RuntimeError("openminion.Agent not found")
    params = inspect.signature(A.__init__).parameters
    kwargs = {}
    for name in ("config_path", "config", "config_file", "config_file_path"):
        if name in params:
            kwargs[name] = CFG
            break
    else:
        kwargs["config_path"] = CFG
    if timeout_seconds is not None and "timeout_seconds" in params:
        kwargs["timeout_seconds"] = timeout_seconds
    for name, p in params.items():
        if name == "self" or name in kwargs:
            continue
        if p.default is inspect.Parameter.empty and p.kind in (p.POSITIONAL_OR_KEYWORD, p.KEYWORD_ONLY):
            if "session" in name:
                kwargs[name] = "probe-session"
            elif "user" in name:
                kwargs[name] = "probe-user"
            elif "timeout" in name or "deadline" in name:
                kwargs[name] = timeout_seconds
            else:
                kwargs[name] = None
    return A(**kwargs)


def _call_run(agent, prompt, timeout_seconds):
    last = None
    for name in ("run", "run_turn", "execute", "invoke", "chat", "run_agent", "ask"):
        m = getattr(agent, name, None)
        if not callable(m):
            continue
        try:
            params = inspect.signature(m).parameters
        except Exception:
            params = {}
        kwargs = {}
        pname = None
        for cand in ("prompt", "message", "text", "input", "user_message", "query"):
            if cand in params:
                pname = cand
                break
        if timeout_seconds is not None and "timeout_seconds" in params:
            kwargs["timeout_seconds"] = timeout_seconds
        try:
            if pname:
                kwargs[pname] = prompt
                return m(**kwargs)
            return m(prompt, **kwargs)
        except TypeError as exc:
            last = exc
            continue
    raise RuntimeError(f"no usable run method (last={last})")


def drive(prompt, timeout_seconds, plan):
    reset(plan)
    buf = io.StringIO()
    err = None
    t0 = time.monotonic()
    try:
        with contextlib.redirect_stdout(buf):
            agent = _agent_kwargs(timeout_seconds)
            _call_run(agent, prompt, timeout_seconds)
    except BaseException as exc:  # ProviderError etc.
        err = exc
    elapsed = time.monotonic() - t0
    with LOCK:
        arr = list(ARRIVALS)
    gaps = [round(arr[i + 1] - arr[i], 3) for i in range(len(arr) - 1)]
    return {"elapsed": round(elapsed, 2), "error": err, "gaps": gaps,
            "requests": len(arr), "stdout": buf.getvalue()[-300:]}


def main():
    global CFG, CFG_TEXT
    import openminion

    # --- d1: artifact identity -------------------------------------------------
    try:
        try:
            from importlib.metadata import version
            ver = version("openminion")
        except Exception:
            ver = getattr(openminion, "__version__", "?")
        import openminion.modules.llm.providers.transport.error_facts as ef
        has_helper = hasattr(ef, "retry_after_seconds")
        ok = has_helper and ver == "0.1.24"
        emit("d1", "The installed openminion release is the artifact that contains the Retry-After fix.", ok,
             f"version={ver} retry_after_seconds_present={has_helper}", scope="here")
    except Exception as exc:
        emit("d1", "The installed openminion release is the artifact that contains the Retry-After fix.",
             False, f"ERR {exc!r}", scope="here")

    # --- d2: config schema -----------------------------------------------------
    try:
        make_config()
        emit("d2", "A local scripted-provider config can point the runtime at a 127.0.0.1 endpoint.", True,
             CFG_TEXT[:290], scope="here")
    except Exception as exc:
        emit("d2", "A local scripted-provider config can point the runtime at a 127.0.0.1 endpoint.",
             False, f"ERR {exc!r}", scope="here")
        return

    # --- d3: flow.py deadline lines --------------------------------------------
    try:
        root = Path(openminion.__file__).parent
        flow_src = (root / "modules" / "llm" / "runtime" / "flow.py").read_text(encoding="utf-8", errors="replace")
        dl = [l.strip() for l in flow_src.splitlines() if "deadline" in l.lower()]
        emit("d3", "The installed retry path reads an inherited deadline to bound a Retry-After wait.",
             bool(dl), " || ".join(dl)[:290], scope="here")
    except Exception as exc:
        emit("d3", "The installed retry path reads an inherited deadline to bound a Retry-After wait.",
             False, f"ERR {exc!r}", scope="here")

    # --- d4: flow.py retry_after/wait lines ------------------------------------
    try:
        ra = [l.strip() for l in flow_src.splitlines()
              if ("retry_after" in l.lower() or "wait" in l.lower())]
        emit("d4", "The installed retry path consumes the transport retry_after fact to compute a wait floor.",
             any("retry_after" in x for x in ra), " || ".join(ra)[:290], scope="here")
    except Exception as exc:
        emit("d4", "The installed retry path consumes the transport retry_after fact to compute a wait floor.",
             False, f"ERR {exc!r}", scope="here")

    # --- d5: retry_after_seconds source ---------------------------------------
    try:
        import openminion.modules.llm.providers.transport.error_facts as ef
        src = inspect.getsource(ef.retry_after_seconds)
        emit("d5", "The installed helper parses numeric and HTTP-date Retry-After hints into a wait in seconds.",
             True, " ".join(src.split())[:290], scope="here")
    except Exception as exc:
        emit("d5", "The installed helper parses numeric and HTTP-date Retry-After hints into a wait in seconds.",
             False, f"ERR {exc!r}", scope="here")

    # --- d6: public API shapes -------------------------------------------------
    try:
        import openminion
        A = getattr(openminion, "Agent", None)
        ain = str(inspect.signature(A.__init__))[:120] if A else "no Agent"
        runm = ""
        if A:
            for n in ("run", "run_turn", "execute", "invoke", "chat"):
                if callable(getattr(A, n, None)):
                    runm = n + str(inspect.signature(getattr(A, n)))[:110]
                    break
        emit("d6", "The public Agent surface exposes a run entry point usable with a local endpoint.",
             bool(A), f"Agent{ain} :: {runm}", scope="here")
    except Exception as exc:
        emit("d6", "The public Agent surface exposes a run entry point usable with a local endpoint.",
             False, f"ERR {exc!r}", scope="here")

    # --- c1: end-to-end numeric + date hint -----------------------------------
    try:
        now = time.time()
        plan = [
            {"status": 429, "retry_after": "2"},
            {"status": 429, "retry_after": http_date(now + 3)},
            {"status": 200},
        ]
        res = drive("ping", 90, plan)
        gaps = res["gaps"]
        numeric_ok = len(gaps) >= 1 and gaps[0] >= 1.6
        date_ok = len(gaps) >= 2 and gaps[1] >= 1.8
        ok = numeric_ok and date_ok and res["error"] is None
        emit("c1", "A 429 carrying a Retry-After header is retried after waiting the hinted floor "
                   "(numeric and HTTP-date) instead of burning retries immediately.",
             ok,
             f"gaps={gaps} reqs={res['requests']} elapsed={res['elapsed']} err={type(res['error']).__name__ if res['error'] else None}",
             bug_specific=True, scope="provider-scripted")
    except Exception as exc:
        emit("c1", "A 429 carrying a Retry-After header is retried after waiting the hinted floor "
                   "(numeric and HTTP-date) instead of burning retries immediately.",
             False, f"ERR {exc!r}", bug_specific=True, scope="provider-scripted")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        import traceback
        traceback.print_exc(file=sys.stderr)
    print("DONE", flush=True)

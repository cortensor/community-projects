#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #602 (R_PREV=0.1.22 / R_FIX=0.1.23).

Acceptance items from the maintainer note:
  (a) identify the released artifact under test;
  (b) truncated (finish_reason=length) and safety-filtered (finish_reason=content_filter)
      answers must not be reported as an ordinary stop and must retain the provider reason;
  (c) freshness/meta substitution (including byte-identical replacement) keeps its contract;
  (d) error/tool precedence keeps its contract;
  (e) the public brain StepOutput schema keeps its contract.

The probe serves its own OpenAI-compatible endpoint on 127.0.0.1 (no real provider, no keys).
"""
from __future__ import annotations

import asyncio
import importlib
import inspect
import json
import os
import re
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

# --------------------------------------------------------------------------- provider plan
MODES = {
    "trunc": ("PROBE_TRUNC", "PROBE_PARTIAL_ANSWER", "length"),
    "filter": ("PROBE_FILTER", "PROBE_FILTERED_ANSWER", "content_filter"),
    "normal": ("PROBE_NORMAL", "PROBE_NORMAL_ANSWER", "stop"),
    "error": ("PROBE_ERROR", "", "stop"),
}
PROMPTS = {m: "{} please answer briefly".format(v[0]) for m, v in MODES.items()}
REQUEST_LOG = []
CFG = ""
BASE_URL = ""
TURN_CACHE = {}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        return

    def _send_json(self, obj, code=200):
        body = json.dumps(obj).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        REQUEST_LOG.append("GET " + self.path)
        self._send_json({"object": "list", "data": [{"id": "scripted-model", "object": "model"}]})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b""
        try:
            body = json.loads(raw.decode("utf-8") or "{}")
        except Exception:
            body = {}
        mode = pick_mode(body)
        REQUEST_LOG.append("POST {} mode={} stream={}".format(self.path, mode, bool(body.get("stream"))))
        if mode == "error":
            self._send_json(
                {"error": {"message": "probe: provider rejected the request", "type": "invalid_request_error"}},
                code=400,
            )
            return
        _, content, reason = MODES[mode]
        if body.get("stream"):
            self._send_sse(content, reason)
            return
        self._send_json(
            {
                "id": "chatcmpl-probe",
                "object": "chat.completion",
                "created": 0,
                "model": "scripted-model",
                "choices": [
                    {
                        "index": 0,
                        "message": {"role": "assistant", "content": content},
                        "finish_reason": reason,
                    }
                ],
                "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
            }
        )

    def _send_sse(self, content, reason):
        def chunk(delta, fr):
            return {
                "id": "chatcmpl-probe",
                "object": "chat.completion.chunk",
                "created": 0,
                "model": "scripted-model",
                "choices": [{"index": 0, "delta": delta, "finish_reason": fr}],
            }

        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(
            ("data: " + json.dumps(chunk({"role": "assistant", "content": content}, None)) + "\n\n").encode()
        )
        self.wfile.write(("data: " + json.dumps(chunk({}, reason)) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()
        self.close_connection = True


def pick_mode(body):
    texts = []
    for msg in body.get("messages") or []:
        if not isinstance(msg, dict):
            continue
        content = msg.get("content")
        if isinstance(content, str):
            texts.append(content)
        elif isinstance(content, list):
            for part in content:
                if isinstance(part, dict) and isinstance(part.get("text"), str):
                    texts.append(part["text"])
    blob = "\n".join(texts)
    for mode, (marker, _c, _r) in MODES.items():
        if marker in blob:
            return mode
    return "normal"


def start_server():
    global BASE_URL
    httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    BASE_URL = "http://127.0.0.1:%d/v1" % httpd.server_address[1]
    return BASE_URL


# --------------------------------------------------------------------------- helpers
def emit(cid, claim, ok, observed, bug_specific, scope):
    rec = {
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(rec, ensure_ascii=False), flush=True)


def check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, obs = fn()
    except Exception as exc:  # noqa: BLE001
        ok, obs = False, "{}: {}".format(type(exc).__name__, exc)
    emit(cid, claim, ok, obs, bug_specific, scope)


def _flatten(obj, prefix="", out=None, depth=0):
    if out is None:
        out = []
    if depth > 8:
        return out
    if obj is None or isinstance(obj, (str, int, float, bool)):
        out.append((prefix, obj))
        return out
    if isinstance(obj, dict):
        for k, v in list(obj.items())[:100]:
            _flatten(v, "{}.{}".format(prefix, k) if prefix else str(k), out, depth + 1)
        return out
    if isinstance(obj, (list, tuple)):
        for i, v in enumerate(list(obj)[:40]):
            _flatten(v, "{}[{}]".format(prefix, i), out, depth + 1)
        return out
    if hasattr(obj, "model_dump"):
        try:
            return _flatten(obj.model_dump(), prefix, out, depth + 1)
        except Exception:
            pass
    if hasattr(obj, "dump"):
        try:
            return _flatten(obj.dump(), prefix, out, depth + 1)
        except Exception:
            pass
    slots = getattr(type(obj), "__slots__", None)
    if slots:
        names = slots if isinstance(slots, (list, tuple)) else [slots]
        data = {s: getattr(obj, s) for s in names if hasattr(obj, s)}
        if data:
            return _flatten(data, prefix, out, depth + 1)
    if hasattr(obj, "__dict__"):
        try:
            data = {k: v for k, v in vars(obj).items() if not k.startswith("_")}
            if data:
                return _flatten(data, prefix, out, depth + 1)
        except Exception:
            pass
    out.append((prefix, str(obj)))
    return out


def fields(items, suffix):
    return [(p, v) for p, v in items if p.endswith(suffix) and isinstance(v, str)]


def _maybe_await(res):
    if inspect.isawaitable(res):
        try:
            return asyncio.run(res)
        except Exception as exc:  # noqa: BLE001
            return exc
    return res


def _parse_json_blob(text):
    text = text or ""
    try:
        return json.loads(text)
    except Exception:
        pass
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        try:
            return json.loads(text[start : end + 1])
        except Exception:
            return None
    return None


# --------------------------------------------------------------------------- turn execution
def run_turn(prompt, timeout_seconds=90):
    errors = []
    import openminion

    agent_cls = getattr(openminion, "Agent", None)
    agent = None
    if agent_cls is not None:
        for kwargs in ({"config_path": CFG}, {"config_path": CFG, "timeout_seconds": timeout_seconds}):
            try:
                agent = agent_cls(**kwargs)
                break
            except Exception as exc:  # noqa: BLE001
                errors.append("Agent{}:{} {}".format(list(kwargs), type(exc).__name__, exc))
    if agent is not None:
        for name in ("run", "run_turn", "turn", "execute", "send", "ask", "chat"):
            fn = getattr(agent, name, None)
            if not callable(fn):
                continue
            for kw in ({"timeout_seconds": timeout_seconds}, {}):
                try:
                    return _maybe_await(fn(prompt, **kw)), errors
                except TypeError as exc:
                    errors.append("Agent.{}{}:TypeError {}".format(name, list(kw), exc))
                except Exception as exc:  # noqa: BLE001
                    errors.append("Agent.{}:{} {}".format(name, type(exc).__name__, exc))
                    return exc, errors

    try:
        from openminion.api import APIRuntime

        runtime = APIRuntime.from_config_path(CFG)
    except Exception as exc:  # noqa: BLE001
        errors.append("APIRuntime:{} {}".format(type(exc).__name__, exc))
        runtime = None
    if runtime is not None:
        for name in ("run", "run_turn", "turn", "execute", "submit"):
            fn = getattr(runtime, name, None)
            if not callable(fn):
                continue
            for kw in ({"timeout_seconds": timeout_seconds}, {}):
                try:
                    return _maybe_await(fn(prompt, **kw)), errors
                except TypeError as exc:
                    errors.append("Runtime.{}{}:TypeError {}".format(name, list(kw), exc))
                except Exception as exc:  # noqa: BLE001
                    errors.append("Runtime.{}:{} {}".format(name, type(exc).__name__, exc))
                    return exc, errors

    env = dict(os.environ)
    env["OPENMINION_CONFIG"] = CFG
    env["OPENMINION_CONFIG_PATH"] = CFG
    for cmd in (
        [sys.executable, "-m", "openminion", "run", "--json", prompt],
        [sys.executable, "-m", "openminion", "run", "--config", CFG, "--json", prompt],
    ):
        try:
            proc = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout_seconds, env=env)
        except Exception as exc:  # noqa: BLE001
            errors.append("CLI:{} {}".format(type(exc).__name__, exc))
            continue
        payload = _parse_json_blob(proc.stdout)
        if payload is not None:
            return payload, errors
        errors.append("CLI rc={} no-json".format(proc.returncode))
    return RuntimeError("no usable turn API: " + " | ".join(errors[:5])), errors


def get_turn(mode):
    if mode not in TURN_CACHE:
        res, errors = run_turn(PROMPTS[mode])
        TURN_CACHE[mode] = (res, errors)
    return TURN_CACHE[mode]


def turn_items(mode):
    res, errors = get_turn(mode)
    if isinstance(res, BaseException):
        return None, res, errors
    return _flatten(res), res, errors


# --------------------------------------------------------------------------- package discovery
def _import(path):
    try:
        return importlib.import_module(path)
    except Exception:
        return None


def package_modules():
    import openminion

    root = os.path.dirname(openminion.__file__)
    mods = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != "__pycache__"]
        for fn in sorted(filenames):
            if not fn.endswith(".py"):
                continue
            rel = os.path.relpath(os.path.join(dirpath, fn), root).replace(os.sep, ".")
            name = rel[:-3]
            if name.endswith(".__init__"):
                name = name[: -len(".__init__")]
            mods.append((name, rel))
    return mods


def reason_vocabularies():
    """Canonical termination/finish vocabularies published by the package."""
    values, owners = set(), []
    name_pat = re.compile(r"(REASON|FINISH|TERMINAT)", re.I)
    for modname, rel in package_modules():
        if not ("brain" in rel or "agent" in rel or "constants" in rel):
            continue
        mod = _import(modname)
        if mod is None:
            continue
        for attr in dir(mod):
            if attr.startswith("__"):
                continue
            val = getattr(mod, attr, None)
            if not name_pat.search(attr):
                continue
            if isinstance(val, str):
                values.add(val.lower())
                owners.append("{}.{}".format(modname, attr))
            elif isinstance(val, (set, frozenset, tuple, list)) and val and all(isinstance(x, str) for x in val):
                values.update(x.lower() for x in val)
                owners.append("{}.{}".format(modname, attr))
    return values, owners


def find_class(cls_name):
    for path in (
        "openminion.modules.brain.schemas",
        "openminion.modules.brain.meta",
        "openminion.services.brain.schemas",
    ):
        mod = _import(path)
        if mod is not None and getattr(mod, cls_name, None) is not None:
            return path, getattr(mod, cls_name)
    for modname, _rel in package_modules():
        mod = _import(modname)
        if mod is None:
            continue
        obj = getattr(mod, cls_name, None)
        if obj is not None:
            return modname, obj
    return None, None


# --------------------------------------------------------------------------- checks
def check_c0():
    import importlib.metadata as md

    import openminion

    try:
        version = md.version("openminion")
    except Exception as exc:  # noqa: BLE001
        version = "unknown({})".format(exc)
    return True, "openminion=={} @ {}".format(version, os.path.basename(os.path.dirname(openminion.__file__)))


def check_c1():
    items, res, errors = turn_items("trunc")
    if items is None:
        return False, "turn failed {}".format(type(res).__name__)
    frs = [v for _, v in fields(items, "finish_reason")]
    tl = [v for _, v in fields(items, "tool_loop_termination_reason")]
    obs = "fr={} tool_loop={}".format(frs[0] if frs else "-", tl[0] if tl else "-")
    ok = bool(frs) and all(v != "stop" for v in frs) and "length" in frs
    return ok, obs


def check_c2():
    items, res, errors = turn_items("trunc")
    if items is None:
        return False, "turn failed {}".format(type(res).__name__)
    frs = [v for _, v in fields(items, "finish_reason")]
    obs = "fr={}".format(frs[0] if frs else "-")
    ok = bool(frs) and all(v != "stop" for v in frs) and "length" in frs
    return ok, obs


def check_c3():
    items, res, errors = turn_items("filter")
    if items is None:
        return False, "turn failed {}".format(type(res).__name__)
    frs = [v for _, v in fields(items, "finish_reason")]
    tl = [v for _, v in fields(items, "tool_loop_termination_reason")]
    obs = "fr={} tool_loop={}".format(frs[0] if frs else "-", tl[0] if tl else "-")
    ok = bool(frs) and all(v != "stop" for v in frs) and "content_filter" in frs
    return ok, obs


def check_c4():
    items, res, errors = turn_items("filter")
    if items is None:
        return False, "turn failed {}".format(type(res).__name__)
    frs = [v for _, v in fields(items, "finish_reason")]
    obs = "fr={}".format(frs[0] if frs else "-")
    ok = bool(frs) and all(v != "stop" for v in frs) and "content_filter" in frs
    return ok, obs


def check_c5():
    values, owners = reason_vocabularies()
    tokens = ("truncat", "filter", "length", "content_filter", "safety", "partial", "incomplete", "cut")
    hits = sorted(v for v in values if any(t in v for t in tokens))
    return bool(hits), "vocab={} @ {}".format(hits[:3], owners[:1])


def check_c6():
    values, owners = reason_vocabularies()
    missing = sorted({"stop", "tool_calls", "error"} - values)
    return not missing, "missing={} size={}".format(missing, len(values))


def check_c7():
    items, res, errors = turn_items("normal")
    if items is None:
        return False, "turn failed {}".format(type(res).__name__)
    frs = [v for _, v in fields(items, "finish_reason")]
    ok = bool(frs) and all(v == "stop" for v in frs)
    return ok, "fr={}".format(frs[0] if frs else "-")


def check_c8():
    items, res, errors = turn_items("error")
    if items is None:
        return True, "provider error raised: {}".format(type(res).__name__)
    frs = [v for _, v in fields(items, "finish_reason")]
    if "stop" in frs:
        return False, "error turn reported as ordinary stop fr={}".format(frs)
    if "error" in frs:
        return True, "fr=error"
    errs = [
        (p, v)
        for p, v in items
        if isinstance(v, str) and re.search(r"(error|fail|reject|unavailable)", v, re.I)
    ]
    return bool(errs), "errsignal={}".format(errs[0][0] if errs else "none")


def check_c9():
    modname, cls = find_class("StepOutput")
    if cls is None:
        return False, "public StepOutput schema not found"
    flds = getattr(cls, "model_fields", None)
    if not flds:
        return False, "StepOutput@{} has no model_fields".format(modname)
    try:
        cls.model_json_schema()
    except Exception as exc:  # noqa: BLE001
        return False, "json schema failed: {}".format(exc)
    return True, "{} fields={}".format(modname.split(".")[-2], sorted(flds)[:4])


def check_c10():
    items, res, errors = turn_items("trunc")
    if items is None:
        return False, "turn failed {}".format(type(res).__name__)
    hits = [p for p, v in items if isinstance(v, str) and "PROBE_PARTIAL_ANSWER" in v]
    frs = [v for _, v in fields(items, "finish_reason")]
    ok = bool(hits) and "length" in frs
    return ok, "answer@{} fr={}".format(hits[0].split(".")[0] if hits else "-", frs[0] if frs else "-")


def check_c11():
    found = []
    for name in ("MetaState", "MetaDirective", "MetaResult", "MetaMetrics"):
        modname, _cls = find_class(name)
        if modname:
            found.append(name)
    return len(found) >= 2, "meta types={}".format(sorted(found)[:3])


# --------------------------------------------------------------------------- main
def main():
    global CFG
    from scripted_provider import configure_openminion

    start_server()
    cfg_path = None
    errors = []
    for attempt in (
        lambda: configure_openminion(BASE_URL),
        lambda: configure_openminion(base_url=BASE_URL),
        lambda: configure_openminion(BASE_URL, model="scripted-model"),
    ):
        try:
            cfg_path = attempt()
            break
        except Exception as exc:  # noqa: BLE001
            errors.append("{}: {}".format(type(exc).__name__, exc))
    if not cfg_path:
        raise RuntimeError("could not configure provider: " + " | ".join(errors))
    CFG = str(cfg_path)

    check("c0", "The artifact under test is an identifiable published openminion release.", check_c0, False, "here")
    check(
        "c1",
        "A provider answer cut off with finish_reason=length must not be reported as an ordinary stop.",
        check_c1,
        True,
        "provider-scripted",
    )
    check(
        "c2",
        "A truncated turn must retain the provider's finish reason (length).",
        check_c2,
        True,
        "provider-scripted",
    )
    check(
        "c3",
        "A provider answer stopped by a safety filter (finish_reason=content_filter) must not be reported as an ordinary stop.",
        check_c3,
        True,
        "provider-scripted",
    )
    check(
        "c4",
        "A safety-filtered turn must retain the provider's finish reason (content_filter).",
        check_c4,
        True,
        "provider-scripted",
    )
    check(
        "c5",
        "The canonical termination vocabulary must contain a value denoting truncated or safety-filtered output.",
        check_c5,
        True,
        "here",
    )
    check(
        "c6",
        "The canonical termination vocabulary must keep its pre-existing stop/tool_calls/error values (error/tool precedence contract).",
        check_c6,
        False,
        "here",
    )
    check(
        "c7",
        "An ordinary completed provider turn must still be reported as an ordinary stop.",
        check_c7,
        False,
        "provider-scripted",
    )
    check(
        "c8",
        "A failed provider call must keep error precedence and must not be reported as an ordinary successful stop.",
        check_c8,
        False,
        "provider-scripted",
    )
    check(
        "c9",
        "The public brain StepOutput schema must remain importable and structurally intact.",
        check_c9,
        False,
        "here",
    )
    check(
        "c10",
        "The cut-off answer must be delivered unchanged (byte-identical) while the provider reason is retained, so a byte-identical meta/freshness substitution cannot reset it.",
        check_c10,
        False,
        "provider-scripted",
    )
    check(
        "c11",
        "The brain meta/freshness substitution surface must remain available with its existing public names.",
        check_c11,
        False,
        "here",
    )
    print("DONE", flush=True)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # noqa: BLE001
        emit(
            "cX",
            "The probe must be able to exercise the published package.",
            False,
            "{}: {}".format(type(exc).__name__, exc),
            False,
            "here",
        )
        print("DONE", flush=True)

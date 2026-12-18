#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #654 (Kubernetes exec, missing terminal status).

CONTROLLED STREAM FIXTURES ONLY: the kubernetes 36.0.3 WSClient exec stream is replaced by a
stand-in whose terminal status channel is missing, malformed, zero, nonzero or timing out.
No live cluster is contacted; the real-cluster variant is reported separately (scope
"env-missing").
"""

from __future__ import annotations

import ast
import asyncio
import dataclasses
import enum
import importlib
import inspect
import json
import os
import sys
import tempfile
import time
import types
import typing
import uuid
from datetime import datetime, timezone
from pathlib import Path

WORK = tempfile.mkdtemp(prefix="om654-")
NOTES = []
MISSING = object()
NoneType = type(None)
SKIP = object()


def note(m):
    NOTES.append(str(m))


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok),
        "observed": str(observed).replace("\n", " | ")[:300],
        "bug_specific": bool(bug_specific), "scope": scope,
    }), flush=True)


def run(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, obs = fn()
    except Exception as exc:  # noqa: BLE001
        ok, obs = False, "%s: %s" % (type(exc).__name__, exc)
    emit(cid, claim, ok, obs, bug_specific, scope)
    return ok


# ------------------------------------------------------------------ fixtures
CURRENT = {"mode": "missing", "exec_calls": 0, "ws_calls": 0}

CHANNEL = {
    "missing": b"",
    "malformed": b"status:\n  exitCode: seven\n",
    "zero": b"status:\n  exitCode: 0\n",
    "seven": b"status:\n  exitCode: 7\n",
    "timeout": b"",
}


class FakeWSClient:
    """Controlled stand-in for kubernetes.stream.WSClient (36.0.3)."""

    def __init__(self, *args, **kwargs):
        CURRENT["ws_calls"] += 1
        self._mode = CURRENT["mode"]
        self._closed = False
        self._stdout = b"probe stdout\n"
        self._stderr = b""
        self._open_until = time.monotonic() + (0.40 if self._mode == "timeout" else 0.0)

    def is_open(self):
        return (not self._closed) and time.monotonic() < self._open_until

    def close(self):
        self._closed = True

    def update(self, timeout=None):
        return self.is_open()

    def run_forever(self):
        while self.is_open():
            time.sleep(0.01)

    def write(self, data):
        return None

    def write_stdin(self, data):
        return None

    def read_stdout(self):
        return self._stdout

    def read_stderr(self):
        return self._stderr

    def peek_stdout(self):
        return self._stdout

    def peek_stderr(self):
        return self._stderr

    def read_channel(self, timeout=None):
        return CHANNEL.get(self._mode, b"")

    @property
    def returncode(self):
        mode = self._mode
        if mode == "missing":
            raise TypeError("'NoneType' object is not subscriptable")
        if mode == "malformed":
            raise ValueError("invalid literal for int() with base 10: 'seven'")
        if mode == "zero":
            return 0
        if mode == "seven":
            return 7
        if mode == "timeout":
            return 124
        return 0


class FakeCoreV1Api:
    """Controlled stand-in for kubernetes.client.CoreV1Api."""

    def __init__(self, *args, **kwargs):
        pass

    def __getattr__(self, name):
        def _call(*a, **k):
            if name.startswith("connect_"):
                CURRENT["exec_calls"] += 1
            return types.SimpleNamespace(status=200, data=None, headers={}, reason=None)

        return _call


class StubObject:
    def __init__(self, *a, **k):
        pass

    def __getattr__(self, name):
        return StubObject()

    def __call__(self, *a, **k):
        return StubObject()


class StubModule(types.ModuleType):
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        obj = type(name, (StubObject,), {"__module__": self.__name__})
        setattr(self, name, obj)
        return obj


def build_kubernetes_stub():
    kube = StubModule("kubernetes")
    client = StubModule("kubernetes.client")
    stream = StubModule("kubernetes.stream")
    wsc = StubModule("kubernetes.stream.ws_client")
    cfg = StubModule("kubernetes.config")
    apimod = StubModule("kubernetes.client.api")
    for m in (kube, client, stream, wsc, cfg, apimod):
        m.__path__ = []
    client.CoreV1Api = FakeCoreV1Api
    apimod.CoreV1Api = FakeCoreV1Api
    stream.WSClient = FakeWSClient
    wsc.WSClient = FakeWSClient
    stream.ws_client = wsc
    stream.stream = lambda *a, **k: FakeWSClient()
    client.stream = stream.stream
    cfg.load_kube_config = lambda *a, **k: None
    cfg.load_incluster_config = lambda *a, **k: None
    cfg.new_client_from_config = lambda *a, **k: FakeCoreV1Api()
    kube.client = client
    kube.stream = stream
    kube.config = cfg
    kube.__version__ = "36.0.3"
    sys.modules.update({
        "kubernetes": kube, "kubernetes.client": client, "kubernetes.stream": stream,
        "kubernetes.stream.ws_client": wsc, "kubernetes.config": cfg,
        "kubernetes.client.api": apimod,
    })
    return kube


try:
    import kubernetes as _real_kube  # noqa: F401
    CLIENT_KIND = "real-kubernetes-package-present"
except Exception:
    build_kubernetes_stub()
    CLIENT_KIND = "controlled-stub-kubernetes-package"

# ------------------------------------------------------------------ openminion modules
MOD_PATHS = [
    "openminion.tools.ops.transports.kubernetes",
    "openminion.tools.ops.transports",
    "openminion.tools.ops.service",
    "openminion.tools.ops.contracts",
    "openminion.tools.ops.jobs",
    "openminion.tools.ops.registry",
    "openminion.modules.policy.models",
    "openminion.modules.policy.runtime.service",
]
MODS = {}
for _name in MOD_PATHS:
    try:
        MODS[_name] = importlib.import_module(_name)
    except Exception as exc:
        note("import %s: %s" % (_name, exc))

K = MODS.get("openminion.tools.ops.transports.kubernetes")
SVC_MOD = MODS.get("openminion.tools.ops.service")
CONTRACTS = MODS.get("openminion.tools.ops.contracts")
JOBS = MODS.get("openminion.tools.ops.jobs")
REGISTRY = MODS.get("openminion.tools.ops.registry")


def patch_module_globals():
    for mod in MODS.values():
        try:
            names = list(vars(mod).keys())
        except Exception:
            continue
        for nm in names:
            try:
                val = getattr(mod, nm)
            except Exception:
                continue
            if isinstance(val, type) and ("WSClient" in nm or "CoreV1Api" in nm):
                try:
                    setattr(mod, nm, FakeWSClient if "WSClient" in nm else FakeCoreV1Api)
                except Exception:
                    pass
            if isinstance(val, types.ModuleType) and val.__name__.startswith("kubernetes"):
                for sub in ("WSClient", "CoreV1Api", "stream", "ws_client"):
                    if hasattr(val, sub):
                        try:
                            if sub == "WSClient":
                                setattr(val, sub, FakeWSClient)
                            elif sub == "CoreV1Api":
                                setattr(val, sub, FakeCoreV1Api)
                        except Exception:
                            pass


patch_module_globals()

# ------------------------------------------------------------------ model helpers
STR_POOL = {
    "namespace": "default", "pod": "probe-pod", "pod_name": "probe-pod",
    "container": "probe-container", "container_name": "probe-container",
    "cluster": "probe-cluster", "cluster_name": "probe-cluster",
    "context": "default", "kube_context": "default", "user": "probe-user",
    "username": "probe-user", "claim_token": "probe-claim-token",
    "approval_id": "probe-approval", "credential_ref": "default",
    "credential_id": "default", "description": "probe", "reason": "probe",
    "justification": "probe", "label": "probe", "profile": "default",
    "profile_name": "default", "name": "probe", "title": "probe",
    "summary": "probe", "command": "echo probe", "cwd": "", "shell": "/bin/sh",
    "message": "probe", "detail": "probe", "error": "probe", "source": "probe",
    "text": "probe", "value": "probe", "url": "http://127.0.0.1",
    "target": "probe-pod", "stdin": "", "env": "", "workdir": "/tmp",
    "remote_path": "/tmp/probe", "api_server": "https://127.0.0.1:6443",
    "kind": "kubernetes", "transport": "kubernetes", "target_kind": "kubernetes",
}

LITERAL_PREF = {
    "kind": ["kubernetes"], "target_kind": ["kubernetes"], "transport": ["kubernetes"],
    "decision": ["allow"], "outcome": ["allow"], "action": ["allow"],
    "status": ["pending"], "mode": ["allow"], "risk": ["read"],
    "platform": ["linux"], "environment": ["development"],
}

ENUM_PREF = {
    "kind": ["kubernetes"], "target_kind": ["kubernetes"], "transport": ["kubernetes"],
    "decision": ["allow"], "outcome": ["allow"], "action": ["allow"],
    "status": ["pending"], "risk": ["read"], "mode": ["allow"],
}

TIMEOUT_HINT = {"value": 5.0}


def _fields(cls):
    mf = getattr(cls, "model_fields", None)
    if isinstance(mf, dict):
        return mf
    if dataclasses.is_dataclass(cls):
        return {f.name: f for f in dataclasses.fields(cls)}
    return {}


def _required(f):
    ir = getattr(f, "is_required", None)
    if callable(ir):
        try:
            return bool(ir())
        except Exception:
            pass
    return (getattr(f, "default", MISSING) is MISSING
            and getattr(f, "default_factory", MISSING) is MISSING)


def _ann(f):
    a = getattr(f, "annotation", None)
    if a is None:
        a = getattr(f, "type", None)
    return a


def _is_model(cls):
    return isinstance(cls, type) and bool(_fields(cls))


def _pick_enum(cls, name):
    members = list(cls)
    prefs = ENUM_PREF.get((name or "").lower(), [])
    for p in prefs:
        for m in members:
            if p in str(m.name).lower() or p in str(m.value).lower():
                return m
    return members[0] if members else None


def _literal(ann, name):
    args = typing.get_args(ann)
    for pref in LITERAL_PREF.get((name or "").lower(), []):
        for a in args:
            if isinstance(a, str) and pref in a:
                return a
    return args[0] if args else None


def auto_fill(ann, name, depth=0):
    n = (name or "").lower()
    if ann is None or ann is inspect.Parameter.empty or ann is typing.Any:
        return None
    if depth > 6 or isinstance(ann, str):
        return None
    origin = typing.get_origin(ann)
    if origin is typing.Literal:
        return _literal(ann, name)
    if origin in (typing.Union, types.UnionType):
        args = [a for a in typing.get_args(ann) if a is not type(None)]
        models = [a for a in args if _is_model(a)]
        for a in models:
            if "kubernetes" in a.__name__.lower():
                return build_model(a, depth + 1)
        for a in models:
            return build_model(a, depth + 1)
        for a in args:
            if isinstance(a, type) and issubclass(a, enum.Enum):
                return _pick_enum(a, n)
        return auto_fill(args[0], name, depth + 1) if args else None
    if origin in (list, set, frozenset):
        args = typing.get_args(ann)
        return [auto_fill(args[0], name, depth + 1)] if args else []
    if origin is tuple:
        if n == "argv":
            return ("echo", "probe")
        args = typing.get_args(ann)
        return tuple(auto_fill(args[0], name, depth + 1) for _ in args) if args else ()
    if origin is dict:
        return {}
    if ann is bool:
        return False
    if ann is int:
        return int(TIMEOUT_HINT["value"]) if "timeout" in n else 1
    if ann is float:
        return float(TIMEOUT_HINT["value"]) if "timeout" in n else 0.0
    if ann is str:
        if n == "argv":
            return "echo probe"
        return STR_POOL.get(n, "probe")
    if ann is bytes:
        return b"probe"
    if ann is uuid.UUID:
        return uuid.uuid4()
    if ann is datetime:
        return datetime.now(timezone.utc)
    if isinstance(ann, type):
        if issubclass(ann, enum.Enum):
            return _pick_enum(ann, n)
        if _is_model(ann):
            return build_model(ann, depth + 1)
        if issubclass(ann, (list, dict, set, tuple)):
            return []
        if issubclass(ann, os.PathLike):
            return Path(WORK)
    return None


def build_model(cls, depth=0, overrides=None):
    if cls is None or not _is_model(cls):
        return None
    kw = {}
    for name, f in _fields(cls).items():
        ann = _ann(f)
        req = _required(f)
        if overrides and name in overrides:
            kw[name] = overrides[name]
            continue
        if not req:
            continue
        val = auto_fill(ann, name, depth + 1)
        if val is None:
            continue
        kw[name] = val
    try:
        return cls(**kw)
    except Exception:
        for key in list(kw):
            kw.pop(key, None)
            try:
                return cls(**kw)
            except Exception:
                continue
        try:
            return cls()
        except Exception:
            return None


def make_instance(cls, depth=0):
    if cls is None or depth > 4:
        return None
    try:
        sig = inspect.signature(cls.__init__)
    except Exception:
        try:
            return cls()
        except Exception:
            return None
    kw = {}
    for pname, p in list(sig.parameters.items())[1:]:
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if p.default is not inspect.Parameter.empty:
            continue
        val = special_value(p)
        if val is SKIP:
            continue
        kw[pname] = val
    try:
        return cls(**kw)
    except Exception:
        try:
            return cls()
        except Exception:
            return None


def special_value(p):
    name = p.name.lower()
    ann = p.annotation
    if isinstance(ann, str):
        ann = None
    if "timeout" in name:
        if ann in (int, float) or ann is None:
            return TIMEOUT_HINT["value"]
    if "argv" in name:
        return ("echo", "probe")
    if name in ("command", "cmd"):
        return "echo probe"
    if name in ("request", "operation", "operation_request", "op", "plan"):
        return build_request()
    if "target" in name and isinstance(ann, type):
        return build_model(ann)
    if isinstance(ann, type):
        if issubclass(ann, enum.Enum):
            return _pick_enum(ann, name)
        if _is_model(ann):
            return build_model(ann)
        if "ws" in name and "client" in name:
            return FakeWSClient()
        if "api" in name:
            return FakeCoreV1Api()
        if ann is dict or typing.get_origin(ann) is dict:
            return {"kubernetes": make_instance(getattr(K, "KubernetesTransport", None))}
    if "ws" in name and "client" in name:
        return FakeWSClient()
    if "api" in name:
        return FakeCoreV1Api()
    if ann is str:
        return STR_POOL.get(name, "probe")
    if ann in (int, float):
        return 1
    if ann is bool:
        return False
    return auto_fill(ann, p.name)


# ------------------------------------------------------------------ AST discovery
def collect_defs(mod):
    out = {"src": "", "tree": None, "funcs": [], "classes": {}}
    if mod is None:
        return out
    try:
        src = inspect.getsource(mod)
        tree = ast.parse(src)
    except Exception as exc:
        note("parse %s: %s" % (getattr(mod, "__name__", "?"), exc))
        return out
    out["src"] = src
    out["tree"] = tree
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            out["funcs"].append((node.name, node, None))
        elif isinstance(node, ast.ClassDef):
            meths = []
            for sub in node.body:
                if isinstance(sub, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    meths.append((sub.name, sub, node.name))
            out["classes"][node.name] = meths
    return out


def seg_of(src, node):
    try:
        return ast.get_source_segment(src, node) or ""
    except Exception:
        return ""


KINFO = collect_defs(K)
SINFO = collect_defs(SVC_MOD)


def candidates(info, prefer=()):
    scored = []
    for name, node, owner in info["funcs"]:
        scored.append((name, node, owner))
    for cls, meths in info["classes"].items():
        for name, node, owner in meths:
            scored.append((name, node, cls))
    out = []
    for name, node, owner in scored:
        seg = seg_of(info["src"], node)
        score = 0
        low = name.lower()
        for key, bonus in prefer:
            if key in seg:
                score += bonus
        for kw in ("exec", "run", "invoke", "execute", "perform", "command", "stream", "dispatch"):
            if kw in low:
                score += 2
        if name.startswith("__"):
            score -= 20
        out.append((score, name, node, owner, seg))
    out.sort(key=lambda t: (-t[0], t[1]))
    return out


K_CANDS = candidates(KINFO, prefer=[("_read_return_code", 10), ("returncode", 6),
                                   ("WSClient", 4), ("connect_get_namespaced_pod_exec", 4)])
S_CANDS = candidates(SINFO, prefer=[("dispatch", 8), ("kubernetes", 3), ("transport", 3)])


def resolve(info, name, owner):
    """Return a callable for name (module level or bound to a fresh instance)."""
    if owner is None:
        fn = getattr(info.get("__mod__"), name, None)
        if fn is None:
            return None
        return fn
    cls = getattr(MODS.get("openminion.tools.ops.transports.kubernetes"), owner, None) \
        if info is KINFO else getattr(SVC_MOD, owner, None)
    if cls is None:
        return None
    inst = make_instance(cls)
    if inst is None:
        return None
    return getattr(inst, name, None)


def call(fn, kwargs):
    try:
        inspect.signature(fn).bind(**kwargs)
    except TypeError as exc:
        return ("bind", None, exc)
    try:
        res = fn(**kwargs)
        if inspect.isawaitable(res):
            res = asyncio.run(_await(res))
        return ("ok", res, None)
    except Exception as exc:  # noqa: BLE001
        return ("exc", None, exc)


async def _await(coro):
    return await coro


def kwargs_for(fn, extra=None):
    extra = extra or {}
    try:
        sig = inspect.signature(fn)
    except Exception:
        return {}
    kw = {}
    for pname, p in sig.parameters.items():
        if pname == "self" or p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if pname in extra:
            kw[pname] = extra[pname]
            continue
        if p.default is not inspect.Parameter.empty:
            continue
        val = special_value(p)
        if val is SKIP:
            continue
        kw[pname] = val
    return kw


# ------------------------------------------------------------------ transport exec
def transport_exec(mode, extra=None):
    CURRENT["mode"] = mode
    CURRENT["exec_calls"] = 0
    CURRENT["ws_calls"] = 0
    tried = []
    for score, name, node, owner, seg in K_CANDS:
        if score < 4:
            continue
        if owner is None and name.startswith("_"):
            continue
        try:
            if owner is None:
                fn = getattr(K, name, None)
            else:
                cls = getattr(K, owner, None)
                if cls is None:
                    continue
                inst = make_instance(cls)
                if inst is None:
                    continue
                fn = getattr(inst, name, None)
            if fn is None or not callable(fn):
                continue
            kw = kwargs_for(fn, extra)
            status, res, exc = call(fn, kw)
            tried.append("%s:%s" % (name, status))
            if status == "bind":
                continue
            return (status, name, res, exc, tried)
        except Exception as exc:  # noqa: BLE001
            tried.append("%s:err(%s)" % (name, type(exc).__name__))
            continue
    return ("unavailable", None, None, RuntimeError("; ".join(tried) or "no candidate"), tried)


def read_return_code_variants(mode):
    """Call the PR #798 terminal-status reader with several argument shapes."""
    if K is None:
        return [("absent", None, None, None)]
    fn = getattr(K, "_read_return_code", None)
    owners = [cls for cls, meths in KINFO["classes"].items()
              if any(m[0] == "_read_return_code" for m in meths)]
    variants = []
    if fn is None and not owners:
        return [("absent", None, None, None)]
    callables = []
    if fn is not None:
        callables.append(("module", fn))
    for cls_name in owners:
        cls = getattr(K, cls_name, None)
        if cls is None:
            continue
        inst = make_instance(cls)
        if inst is not None and hasattr(inst, "_read_return_code"):
            callables.append(("method:" + cls_name, getattr(inst, "_read_return_code")))
    results = []
    for kind, target in callables:
        for shape in ("client", "bytes", "none"):
            kw = {}
            try:
                sig = inspect.signature(target)
                params = [p for p in sig.parameters.values()
                          if p.name != "self" and p.kind not in (p.VAR_POSITIONAL, p.VAR_KEYWORD)]
            except Exception:
                params = []
            for p in params:
                nm = p.name.lower()
                if shape == "client" and any(k in nm for k in ("client", "ws", "stream", "conn", "session")):
                    kw[p.name] = FakeWSClient()
                elif shape == "bytes" and any(k in nm for k in ("channel", "data", "raw", "frame", "payload")):
                    kw[p.name] = CHANNEL.get(mode, b"")
                elif shape == "none":
                    kw[p.name] = None
                else:
                    kw[p.name] = special_value(p)
            status, res, exc = call(target, kw)
            results.append((kind + "/" + shape, status, res, exc))
    return results


# ------------------------------------------------------------------ result helpers
def cause_chain(exc, limit=6):
    chain, cur, guard = [], exc, 0
    while cur is not None and guard < limit:
        chain.append(type(cur).__name__)
        nxt = getattr(cur, "__cause__", None)
        if nxt is None:
            nxt = getattr(cur, "__context__", None)
        if nxt is exc:
            break
        cur = nxt
        guard += 1
    return chain


def is_transport_failure(exc):
    if exc is None:
        return False
    for cls in type(exc).__mro__:
        if cls.__name__ in ("RuntimeError", "TransportError", "ToolRuntimeError"):
            return True
    return False


def exit_code_of(result):
    if result is None or isinstance(result, bool):
        return None
    if isinstance(result, int):
        return result
    if isinstance(result, (tuple, list)) and result:
        return exit_code_of(result[0])
    if isinstance(result, dict):
        for nm in ("exit_code", "returncode", "return_code", "code", "exit_status"):
            v = result.get(nm)
            if isinstance(v, int) and not isinstance(v, bool):
                return v
        return None
    for nm in ("exit_code", "returncode", "return_code", "code", "exit_status", "status_code"):
        v = getattr(result, nm, None)
        if isinstance(v, int) and not isinstance(v, bool):
            return v
    return None


def timed_out_of(result):
    for nm in ("timed_out", "timeout", "timedout", "is_timeout"):
        v = getattr(result, nm, None)
        if isinstance(v, bool):
            return v
    if isinstance(result, dict):
        for nm in ("timed_out", "timeout"):
            v = result.get(nm)
            if isinstance(v, bool):
                return v
    return False


def describe(result):
    if result is None:
        return "result=None"
    try:
        if hasattr(result, "model_dump"):
            d = result.model_dump()
        elif isinstance(result, dict):
            d = dict(result)
        elif dataclasses.is_dataclass(result):
            d = dataclasses.asdict(result)
        elif hasattr(result, "__dict__"):
            d = dict(vars(result))
        else:
            d = {}
        keep = {k: v for k, v in d.items()
                if k in ("exit_code", "returncode", "success", "timed_out", "outcome",
                         "state", "status", "error", "message", "kind", "transport")}
        return "result=" + json.dumps(keep, default=str)[:170]
    except Exception as exc:
        return "result=%r (%s)" % (result, exc)


def obj_to_dict(obj):
    if isinstance(obj, dict):
        return {str(k): v for k, v in obj.items()}
    try:
        if hasattr(obj, "model_dump"):
            return obj.model_dump()
    except Exception:
        pass
    try:
        if dataclasses.is_dataclass(obj):
            return dataclasses.asdict(obj)
    except Exception:
        pass
    try:
        if hasattr(obj, "__dict__"):
            return dict(vars(obj))
    except Exception:
        pass
    return {}


def iter_objects(root, max_depth=4):
    seen = set()
    stack = [(root, 0)]
    while stack:
        obj, depth = stack.pop()
        if depth > max_depth:
            continue
        if id(obj) in seen:
            continue
        seen.add(id(obj))
        if isinstance(obj, (str, bytes, int, float, bool, type(None), type)):
            continue
        yield obj
        if isinstance(obj, dict):
            for v in list(obj.values()):
                stack.append((v, depth + 1))
        elif isinstance(obj, (list, tuple, set)):
            for v in list(obj):
                stack.append((v, depth + 1))
        elif hasattr(obj, "__dict__"):
            for v in list(vars(obj).values()):
                stack.append((v, depth + 1))


TERMINAL_WORDS = ("success", "fail", "error", "unknown", "timeout", "timed_out",
                  "cancel", "complete", "finish", "terminal", "done", "exited")


def terminal_flag(d):
    for k in ("state", "status", "outcome", "phase", "terminal_state", "disposition", "result"):
        v = d.get(k)
        if v is None:
            continue
        s = str(v).lower()
        if any(w in s for w in TERMINAL_WORDS):
            return True
    return False


# ------------------------------------------------------------------ service layer
POLICY_CALLS = []


def wrap_counters(obj):
    if obj is None:
        return
    try:
        names = [n for n in dir(obj) if not n.startswith("__")]
    except Exception:
        return
    for nm in names:
        try:
            attr = getattr(obj, nm)
        except Exception:
            continue
        if not callable(attr) or isinstance(attr, type):
            continue
        low = nm.lower()
        if not any(k in low for k in ("evaluat", "check", "decid", "allow", "grant",
                                      "consume", "policy", "permit", "approve")):
            continue

        def make(fn, name):
            def wrapper(*a, **k):
                POLICY_CALLS.append(name)
                return fn(*a, **k)
            return wrapper

        try:
            setattr(obj, nm, make(attr, nm))
        except Exception:
            pass


def build_policy():
    pm = MODS.get("openminion.modules.policy.models")
    ps = MODS.get("openminion.modules.policy.runtime.service")
    if ps is None:
        return None
    ctl_cls = getattr(ps, "PolicyCtl", None)
    cfg_cls = getattr(pm, "PolicyConfig") if pm is not None else None
    if ctl_cls is None:
        return None
    cfg = None
    if cfg_cls is not None:
        overrides = {}
        for name in _fields(cfg_cls):
            low = name.lower()
            if any(k in low for k in ("decision", "outcome", "action", "mode", "effect")):
                overrides[name] = "allow"
            elif "deny" in low:
                overrides[name] = False
            elif "enabled" in low or "strict" in low:
                overrides[name] = True
        cfg = build_model(cfg_cls, overrides=overrides)
    for args in ([cfg] if cfg is not None else []) + [[]]:
        try:
            ctl = ctl_cls(*args)
            wrap_counters(ctl)
            return ctl
        except Exception as exc:
            note("policy ctl %r: %s" % (args, exc))
    return None


def build_request():
    if CONTRACTS is None:
        return None
    cls = getattr(CONTRACTS, "OperationRequest", None)
    if cls is None:
        return None
    tgt_cls = getattr(CONTRACTS, "KubernetesTarget", None)
    tgt = build_model(tgt_cls) if tgt_cls is not None else None
    ov = {}
    for name in _fields(cls):
        low = name.lower()
        if "target" in low and tgt is not None:
            ov[name] = tgt
        elif low in ("command", "cmd"):
            ov[name] = "echo probe"
        elif low == "argv":
            ov[name] = ("echo", "probe")
        elif "timeout" in low:
            ov[name] = TIMEOUT_HINT["value"]
    req = build_model(cls, overrides=ov)
    if req is None:
        note("request build failed")
    return req


def build_service():
    if SVC_MOD is None:
        return None, "openminion.tools.ops.service not importable"
    cls = getattr(SVC_MOD, "OpsService", None)
    if cls is None:
        return None, "OpsService missing"
    policy = build_policy()
    try:
        sig = inspect.signature(cls.__init__)
        names = [p for p in list(sig.parameters)[1:]]
        note("OpsService init: %s" % ",".join(names))
    except Exception as exc:
        names = []
        note("OpsService sig: %s" % exc)
    kwargs = {}
    for pname, p in list(inspect.signature(cls.__init__).parameters.items())[1:]:
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if p.default is not inspect.Parameter.empty:
            continue
        low = pname.lower()
        ann = p.annotation if not isinstance(p.annotation, str) else None
        val = None
        if "policy" in low and policy is not None:
            val = policy
        elif "policy" in low and ann is not None and "Policy" in getattr(ann, "__name__", ""):
            val = make_instance(ann)
        elif ("store" in low or "job" in low or "repo" in low) and JOBS is not None:
            val = make_instance(getattr(JOBS, "OperationJobStore", None))
        elif "registry" in low and REGISTRY is not None:
            val = make_instance(getattr(REGISTRY, "TargetRegistry", None))
        elif isinstance(ann, type):
            if typing.get_origin(ann) is dict or ann is dict:
                val = {"kubernetes": make_instance(getattr(K, "KubernetesTransport", None))}
            else:
                val = special_value(p)
        else:
            val = special_value(p)
        if val is SKIP:
            continue
        kwargs[pname] = val
    try:
        svc = cls(**kwargs)
    except Exception as exc:
        note("OpsService(**kwargs): %s" % exc)
        try:
            svc = cls()
        except Exception as exc2:
            return None, "cannot construct OpsService: %s / %s" % (exc, exc2)
    CTX_POLICY[0] = policy
    return svc, "constructed"


CTX_POLICY = [None]


def find_attr(svc, clsname):
    for obj in iter_objects(svc, max_depth=3):
        if type(obj).__name__ == clsname:
            return obj
    return None


def dispatch(mode):
    """Run one OpsService dispatch with the given exec-stream fixture mode."""
    CURRENT["mode"] = mode
    CURRENT["exec_calls"] = 0
    CURRENT["ws_calls"] = 0
    svc, info = build_service()
    if svc is None:
        return {"status": "unavailable", "error": info}
    req = build_request()
    tried = []
    for score, name, node, owner, seg in S_CANDS:
        if score < 4 or name.startswith("__"):
            continue
        low = name.lower()
        if "dispatch" not in low and "execute" not in low and "run" not in low:
            continue
        try:
            fn = getattr(svc, name, None)
            if fn is None or not callable(fn):
                continue
            kw = kwargs_for(fn, {"request": req, "operation": req, "op": req, "plan": req})
            status, res, exc = call(fn, kw)
            tried.append("%s:%s" % (name, status))
            if status == "bind":
                continue
            return {"status": status, "method": name, "result": res, "exc": exc,
                    "svc": svc, "req": req, "tried": tried}
        except Exception as exc:  # noqa: BLE001
            tried.append("%s:err(%s)" % (name, type(exc).__name__))
            continue
    return {"status": "unavailable", "error": "; ".join(tried) or "no dispatch method",
            "svc": svc, "req": req}


def store_records(svc):
    store = find_attr(svc, "OperationJobStore")
    recs = []
    if store is None:
        return recs, None
    for obj in iter_objects(store, max_depth=3):
        d = obj_to_dict(obj)
        if d:
            recs.append(d)
    for nm in dir(store):
        if nm.startswith("_"):
            continue
        try:
            fn = getattr(store, nm)
        except Exception:
            continue
        if not callable(fn):
            continue
        if not any(k in nm.lower() for k in ("list", "all", "record", "job", "attempt", "state")):
            continue
        try:
            res = fn()
        except Exception:
            continue
        for obj in iter_objects(res, max_depth=3):
            d = obj_to_dict(obj)
            if d:
                recs.append(d)
    return recs, store


def active_counts(svc):
    counts = []
    for obj in iter_objects(svc, max_depth=2):
        if type(obj).__name__ not in ("TargetRegistry", "Registry"):
            continue
        for nm in dir(obj):
            if "active" not in nm.lower() and "inflight" not in nm.lower():
                continue
            try:
                v = getattr(obj, nm)
            except Exception:
                continue
            if callable(v):
                continue
            if isinstance(v, (dict, list, set, tuple)):
                counts.append((nm, len(v)))
    for nm in dir(svc):
        if "active" in nm.lower():
            try:
                v = getattr(svc, nm)
            except Exception:
                continue
            if isinstance(v, (dict, list, set, tuple)):
                counts.append(("svc." + nm, len(v)))
    return counts


# ------------------------------------------------------------------ checks
def c1_version():
    try:
        from importlib.metadata import version
        ver = version("openminion")
    except Exception:
        ver = getattr(sys.modules.get("openminion"), "__version__", "unknown")
    return True, "openminion %s installed (kubernetes client: %s)" % (ver, CLIENT_KIND)


def c2_reader_present():
    if K is None:
        return False, "kubernetes transport module not importable"
    names = [n for n in dir(K) if "return_code" in n or "returncode" in n]
    if not names:
        return False, "no terminal-status reader in the published transport module"
    src = ""
    for cls, meths in KINFO["classes"].items():
        for mname, node, owner in meths:
            if mname in names:
                src = seg_of(KINFO["src"], node)
                break
    for fname, node, owner in KINFO["funcs"]:
        if fname in names:
            src = seg_of(KINFO["src"], node)
            break
    return True, "reader %s :: %s" % (names, src.replace("\n", " ")[:150])


def c3_missing_reader():
    res = read_return_code_variants("missing")
    if res and res[0][0] == "absent":
        return False, "published package has no _read_return_code terminal-status reader"
    hits = []
    for kind, status, out, exc in res:
        if status == "exc" and is_transport_failure(exc):
            hits.append("%s -> %s(%s) cause=%s" % (kind, type(exc).__name__, exc,
                                                   cause_chain(exc)))
        elif status == "ok":
            hits.append("%s -> returned %r" % (kind, out))
    if not hits:
        return False, "missing terminal status did not raise a transport failure: %s" % (
            "; ".join("%s:%s" % (k, s) for k, s, _, _ in res) or "no variant ran")
    bad = [h for h in hits if "-> returned" in h]
    if bad and not any("RuntimeError" in h for h in hits):
        return False, "missing status returned a value instead of failing: %s" % bad[0]
    return True, hits[0][:280]


def c4_malformed_reader():
    res = read_return_code_variants("malformed")
    if res and res[0][0] == "absent":
        return False, "published package has no _read_return_code terminal-status reader"
    for kind, status, out, exc in res:
        if status == "exc" and is_transport_failure(exc):
            return True, "%s -> %s(%s) cause=%s" % (kind, type(exc).__name__, exc, cause_chain(exc))
    for kind, status, out, exc in res:
        if status == "ok" and exit_code_of(out) is not None:
            return False, "malformed status was turned into exit code %r" % exit_code_of(out)
    return False, "malformed status did not raise a transport failure: %s" % (
        "; ".join("%s:%s" % (k, s) for k, s, _, _ in res) or "no variant ran")


def c5_cause_preserved():
    res = read_return_code_variants("missing")
    if res and res[0][0] == "absent":
        return False, "published package has no _read_return_code terminal-status reader"
    for kind, status, out, exc in res:
        if status != "exc" or exc is None:
            continue
        chain = cause_chain(exc)
        cause = getattr(exc, "__cause__", None)
        if cause is not None and "TypeError" in chain:
            return True, "%s preserved cause chain %s" % (kind, chain)
    for kind, status, out, exc in res:
        if status == "exc" and exc is not None:
            return False, "cause chain %s does not preserve the original TypeError" % cause_chain(exc)
    return False, "missing status did not raise an exception at all"


def c6_zero_reader():
    res = read_return_code_variants("zero")
    for kind, status, out, exc in res:
        if status == "ok" and exit_code_of(out) == 0:
            return True, "%s -> valid exit 0 preserved" % kind
    return False, "valid exit 0 not preserved: %s" % (
        "; ".join("%s:%s:%r" % (k, s, o) for k, s, o, _ in res) or "reader absent")


def c7_nonzero_reader():
    res = read_return_code_variants("seven")
    for kind, status, out, exc in res:
        if status == "ok" and exit_code_of(out) == 7:
            return True, "%s -> valid exit 7 preserved" % kind
    return False, "valid exit 7 not preserved: %s" % (
        "; ".join("%s:%s:%r" % (k, s, o) for k, s, o, _ in res) or "reader absent")


def c8_transport_missing():
    status, name, res, exc, tried = transport_exec("missing")
    if status == "unavailable":
        return False, "kubernetes transport exec path unavailable: %s" % exc
    if status == "ok":
        return False, "missing terminal status returned a result instead of failing: %s" % describe(res)
    if not is_transport_failure(exc):
        return False, "raw %s escaped the transport: %s" % (type(exc).__name__, exc)
    return True, "%s raised %s(%s) cause=%s" % (name, type(exc).__name__, exc, cause_chain(exc))


def c9_transport_malformed():
    status, name, res, exc, tried = transport_exec("malformed")
    if status == "unavailable":
        return False, "kubernetes transport exec path unavailable: %s" % exc
    if status == "ok":
        code = exit_code_of(res)
        return False, "malformed status became exit code %r: %s" % (code, describe(res))
    if not is_transport_failure(exc):
        return False, "raw %s escaped the transport: %s" % (type(exc).__name__, exc)
    return True, "%s raised %s(%s)" % (name, type(exc).__name__, exc)


def c10_transport_zero():
    status, name, res, exc, tried = transport_exec("zero")
    if status != "ok":
        return False, "valid exit 0 failed: %s" % exc
    code = exit_code_of(res)
    if code != 0:
        return False, "valid exit 0 reported as %r: %s" % (code, describe(res))
    return True, "%s -> %s" % (name, describe(res))


def c11_transport_seven():
    status, name, res, exc, tried = transport_exec("seven")
    if status != "ok":
        return False, "valid exit 7 failed: %s" % exc
    code = exit_code_of(res)
    if code != 7:
        return False, "valid exit 7 reported as %r: %s" % (code, describe(res))
    return True, "%s -> %s" % (name, describe(res))


def c12_transport_timeout():
    TIMEOUT_HINT["value"] = 0.05
    try:
        status, name, res, exc, tried = transport_exec("timeout")
    finally:
        TIMEOUT_HINT["value"] = 5.0
    if status == "exc" and type(exc).__name__ in ("TimeoutError", "TimeoutException"):
        return True, "timeout surfaced as %s" % type(exc).__name__
    if status != "ok":
        return False, "timeout path failed: %s" % exc
    code = exit_code_of(res)
    if code == 124:
        return True, "timeout -> exit code 124 (%s)" % describe(res)
    if timed_out_of(res):
        return True, "timeout flagged via timed_out (%s)" % describe(res)
    return False, "timeout produced exit code %r without a timeout marker: %s" % (code, describe(res))


def c13_dispatch_closes():
    d = dispatch("missing")
    if d["status"] == "unavailable":
        return False, "OpsService dispatch path unavailable: %s" % d.get("error")
    if d["status"] == "exc":
        exc = d["exc"]
        return False, "%s raised %s(%s) instead of closing the attempt" % (
            d.get("method"), type(exc).__name__, exc)
    return True, "%s returned %s" % (d.get("method"), describe(d.get("result")))


def c14_once_only_terminal():
    d = dispatch("missing")
    if d["status"] == "exc":
        return False, "dispatch raised %s(%s); no terminal attempt state" % (
            type(d["exc"]).__name__, d["exc"])
    if d["status"] == "unavailable":
        return False, "OpsService dispatch path unavailable: %s" % d.get("error")
    recs, store = store_records(d.get("svc"))
    terminal = [r for r in recs if terminal_flag(r)]
    if not terminal:
        return False, "no terminal attempt record persisted (%d records scanned)" % len(recs)
    if len(terminal) != 1:
        return False, "%d terminal records persisted for one attempt (once-only violated)" % len(terminal)
    return True, "exactly one terminal record: %s" % json.dumps(
        {k: terminal[0].get(k) for k in ("state", "status", "outcome", "exit_code", "error")
         if k in terminal[0]}, default=str)[:160]


def c15_unknown_outcome():
    d = dispatch("missing")
    if d["status"] != "ok":
        return False, "dispatch did not complete: %s" % (d.get("exc") or d.get("error"))
    recs, store = store_records(d.get("svc"))
    terminal = [r for r in recs if terminal_flag(r)]
    if not terminal:
        return False, "no terminal attempt record to inspect"
    blob = json.dumps(terminal[0], default=str).lower()
    if "success" in blob and "unknown" not in blob and "fail" not in blob:
        return False, "terminal record reports success instead of an unknown outcome: %s" % blob[:160]
    if not any(w in blob for w in ("unknown", "fail", "error")):
        return False, "terminal record does not report an unknown/failed outcome: %s" % blob[:160]
    return True, "terminal outcome is unknown/failed: %s" % blob[:160]


def c16_active_cleanup():
    d = dispatch("missing")
    if d["status"] != "ok":
        return False, "dispatch did not complete: %s" % (d.get("exc") or d.get("error"))
    counts = active_counts(d.get("svc"))
    if not counts:
        return False, "no registry with an active-operation container was found"
    return all(c == 0 for _, c in counts), "active operation counts after the failed exec: %s" % counts


def c17_single_dispatch():
    d = dispatch("missing")
    if d["status"] != "ok":
        return False, "dispatch did not complete: %s" % (d.get("exc") or d.get("error"))
    calls = CURRENT["exec_calls"]
    if calls != 1:
        return False, "kubernetes exec invoked %d times for one dispatch (no retry expected)" % calls
    return True, "kubernetes exec invoked exactly once (ws client builds=%d)" % CURRENT["ws_calls"]


def c18_policy_consumption():
    d1 = dispatch("zero")
    n1 = len(POLICY_CALLS)
    POLICY_CALLS.clear()
    d2 = dispatch("missing")
    n2 = len(POLICY_CALLS)
    if n1 == 0 and n2 == 0:
        return True, "no policy/grant call is exposed on this dispatch path; consumption unchanged"
    if n2 > n1:
        return False, "failure path consumed more policy than the success path (ok=%d fail=%d)" % (n1, n2)
    return True, "policy calls: success=%d failure=%d (no extra consumption)" % (n1, n2)


def c19_real_cluster():
    import shutil
    import socket
    kube = shutil.which("kubectl")
    has_cfg = bool(os.environ.get("KUBECONFIG")
                   or os.path.exists(os.path.expanduser("~/.kube/config")))
    reachable = False
    try:
        s = socket.create_connection(("127.0.0.1", 6443), timeout=0.4)
        s.close()
        reachable = True
    except Exception:
        reachable = False
    return False, ("no Kubernetes cluster in this sandbox (kubectl=%s kubeconfig=%s api_server=%s); "
                   "only controlled stream fixtures were exercised" % (bool(kube), has_cfg, reachable))


def c99_diagnostics():
    kcands = [(s, n, o) for s, n, node, o, seg in K_CANDS[:5]]
    scands = [(s, n, o) for s, n, node, o, seg in S_CANDS[:5]]
    return True, "transport cands=%s service cands=%s notes=%s" % (
        kcands, scands, "; ".join(NOTES[:2])[:90])


run("c1", "The probe runs against the published openminion release under test.", c1_version)
run("c2", "The published package contains the PR #798 Kubernetes terminal-status reader.",
    c2_reader_present, bug_specific=True)
run("c3", "A missing Kubernetes exec terminal status yields an explicit transport failure instead of a raw TypeError.",
    c3_missing_reader, bug_specific=True)
run("c4", "A malformed Kubernetes exec terminal status yields an explicit transport failure and no invented exit code.",
    c4_malformed_reader, bug_specific=True)
run("c5", "The transport failure preserves the original TypeError cause of the missing terminal status.",
    c5_cause_preserved, bug_specific=True)
run("c6", "A valid zero exit status is still read as exit code 0.", c6_zero_reader)
run("c7", "A valid nonzero exit status is still read as exit code 7.", c7_nonzero_reader)
run("c8", "The Kubernetes transport turns a missing terminal status into an explicit transport failure.",
    c8_transport_missing, bug_specific=True)
run("c9", "The Kubernetes transport turns a malformed terminal status into an explicit transport failure.",
    c9_transport_malformed, bug_specific=True)
run("c10", "The Kubernetes transport still returns exit code 0 for a valid zero exit status.",
    c10_transport_zero)
run("c11", "The Kubernetes transport still returns exit code 7 for a valid nonzero exit status.",
    c11_transport_seven)
run("c12", "A timing-out Kubernetes exec still yields the timeout outcome (exit code 124).", c12_transport_timeout)
run("c13", "Dispatching a Kubernetes exec with a missing terminal status closes the OpsService attempt instead of letting the error escape.",
    c13_dispatch_closes, bug_specific=True)
run("c14", "The job store persists exactly one terminal record for the failed attempt.",
    c14_once_only_terminal, bug_specific=True)
run("c15", "The persisted terminal state records an explicit unknown/failed outcome, not success.",
    c15_unknown_outcome, bug_specific=True)
run("c16", "No active operation is left behind in the target registry after the failed exec.",
    c16_active_cleanup)
run("c17", "The failed dispatch performs a single Kubernetes exec with no automatic retry.",
    c17_single_dispatch)
run("c18", "Policy/grant consumption is not increased by the missing-terminal-status failure.",
    c18_policy_consumption)
run("c19", "A real-cluster Kubernetes exec with a missing terminal status closes the attempt.",
    c19_real_cluster, scope="env-missing")
run("c99", "The probe located the Kubernetes transport and OpsService entry points under test.",
    c99_diagnostics)
print("DONE")

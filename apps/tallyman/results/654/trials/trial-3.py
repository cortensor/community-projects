#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #654 (Kubernetes exec, missing terminal status).

CONTROLLED STREAM FIXTURES ONLY: the kubernetes 36.0.3 WSClient exec stream is replaced by a
stand-in whose terminal status channel is missing, malformed, zero, nonzero or timing out.
No live cluster is contacted.  The real-cluster variant is reported separately as scope
"env-missing" (check c14).
"""

from __future__ import annotations

import dataclasses
import enum
import importlib
import importlib.machinery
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

TMP = tempfile.mkdtemp(prefix="om654-")
CTX = {"tmpdir": TMP, "notes": []}
CTX_STR = {
    "operation_id": "probe-op-1", "request_id": "probe-req-1", "job_id": "probe-job-1",
    "attempt_id": "probe-attempt-1", "id": "probe-id-1", "target_id": "probe-target-1",
}


def note(msg):
    CTX["notes"].append(str(msg))


# ------------------------------------------------------------------ reporting
def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    obs = str(observed).replace("\n", " | ")
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok), "observed": obs[:300],
        "bug_specific": bool(bug_specific), "scope": scope,
    }), flush=True)


def run(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, observed = fn()
    except Exception as exc:  # noqa: BLE001
        ok, observed = False, "%s: %s" % (type(exc).__name__, exc)
    emit(cid, claim, ok, observed, bug_specific, scope)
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
        self._deadline = time.monotonic() + 0.30

    def is_open(self):
        if self._mode == "timeout":
            return (not self._closed) and time.monotonic() < self._deadline
        return False

    def close(self):
        self._closed = True

    def update(self, timeout=None):
        if timeout:
            try:
                time.sleep(min(float(timeout), 0.05))
            except Exception:
                pass
        return self.is_open()

    def run_forever(self):
        while self.is_open():
            time.sleep(0.01)

    def write(self, data):
        return None

    def write_stdin(self, data):
        return None

    def read_stdout(self):
        time.sleep(0.002)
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
        m = self._mode
        if m == "missing":
            raise TypeError("'NoneType' object is not subscriptable")
        if m == "malformed":
            raise ValueError("invalid literal for int() with base 10: 'seven'")
        if m == "zero":
            return 0
        if m == "seven":
            return 7
        if m == "timeout":
            return None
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


def _new_module(name):
    mod = types.ModuleType(name)
    mod.__spec__ = importlib.machinery.ModuleSpec(name, None)
    mod.__loader__ = None
    mod.__path__ = []
    return mod


def ensure_kubernetes():
    """Return a kubernetes client package (real if installed, else a controlled stub)."""
    try:
        import kubernetes  # noqa: F401
        return "real-kubernetes-package"
    except Exception:
        kube = _new_module("kubernetes")
        client = _new_module("kubernetes.client")
        stream = _new_module("kubernetes.stream")
        wsc = _new_module("kubernetes.stream.ws_client")
        cfg = _new_module("kubernetes.config")
        client.CoreV1Api = FakeCoreV1Api
        stream.WSClient = FakeWSClient
        wsc.WSClient = FakeWSClient
        cfg.load_kube_config = lambda *a, **k: None
        cfg.load_incluster_config = lambda *a, **k: None
        cfg.new_client_from_config = lambda *a, **k: FakeCoreV1Api()
        kube.client = client
        kube.stream = stream
        kube.config = cfg
        sys.modules.update({
            "kubernetes": kube, "kubernetes.client": client, "kubernetes.stream": stream,
            "kubernetes.stream.ws_client": wsc, "kubernetes.config": cfg,
        })
        return "controlled-stub-kubernetes-package"


def patch_client():
    kind = ensure_kubernetes()
    try:
        import kubernetes
        import kubernetes.client as kc
        import kubernetes.stream as ks
        kc.CoreV1Api = FakeCoreV1Api
        ks.WSClient = FakeWSClient
        try:
            import kubernetes.client.api as kapi
            kapi.CoreV1Api = FakeCoreV1Api
        except Exception:
            pass
        try:
            import kubernetes.stream.ws_client as kwsc
            kwsc.WSClient = FakeWSClient
        except Exception:
            pass
    except Exception as exc:
        note("patch-client: %s" % exc)
    return kind


CLIENT_KIND = patch_client()

# ------------------------------------------------------------------ model filling
MISSING = object()
NoneType = type(None)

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
    "text": "probe", "value": "probe", "path": os.path.join(TMP, "ops-jobs.db"),
    "db_path": os.path.join(TMP, "ops-jobs.db"), "file": os.path.join(TMP, "ops-jobs.db"),
    "url": "http://127.0.0.1", "endpoint": "http://127.0.0.1", "target": "probe-pod",
    "stdin": "", "env": "", "workdir": "/tmp", "remote_path": "/tmp/probe",
}

LITERAL_PREF = {
    "kind": ["kubernetes"], "target_kind": ["kubernetes"], "transport": ["kubernetes"],
    "platform": ["linux"], "environment": ["development"], "risk": ["read"],
    "auth_mode": ["password"], "decision": ["allow"], "outcome": ["allow"],
    "action": ["allow"], "status": ["pending"], "mode": ["allow"],
}

ENUM_PREF = {
    "kind": ["kubernetes"], "target_kind": ["kubernetes"], "transport": ["kubernetes"],
    "decision": ["allow"], "outcome": ["allow"], "action": ["allow"], "status": ["pending"],
    "risk": ["read", "safe", "low"], "mode": ["allow"],
}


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


def _pick_enum(cls, name):
    members = list(cls)
    prefs = ENUM_PREF.get((name or "").lower(), [])
    for p in prefs:
        for m in members:
            if p in str(m.name).lower() or p in str(m.value).lower():
                return m
    return members[0] if members else None


def _is_model(cls):
    return isinstance(cls, type) and bool(_fields(cls))


def auto_fill(ann, name, depth=0):
    n = (name or "").lower()
    if ann is None or ann is inspect.Parameter.empty or ann is typing.Any:
        return None
    if depth > 6:
        return None
    if isinstance(ann, str):
        return None
    origin = typing.get_origin(ann)
    if origin is typing.Literal:
        args = typing.get_args(ann)
        for pref in LITERAL_PREF.get(n, []):
            for a in args:
                if isinstance(a, str) and pref in a:
                    return a
        return args[0] if args else None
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
        return 5 if "timeout" in n else 1
    if ann is float:
        return 0.0
    if ann is str:
        if n in CTX_STR:
            return CTX_STR[n]
        if n == "argv":
            return "echo probe"
        return STR_POOL.get(n, "probe")
    if ann is bytes:
        return b"probe"
    if ann is uuid.UUID:
        return uuid.uuid4()
    if ann is datetime:
        return datetime.now(timezone.utc)
    if ann is Path or (isinstance(ann, type) and issubclass(ann, os.PathLike)):
        return Path(TMP)
    if isinstance(ann, type):
        if issubclass(ann, enum.Enum):
            return _pick_enum(ann, n)
        if _is_model(ann):
            return build_model(ann, depth + 1)
        if issubclass(ann, (list, dict, set, tuple)):
            return []
    return None


WANT = {"target", "kind", "target_kind", "timeout_seconds", "operation_id", "request_id"}


def build_model(cls, depth=0, overrides=None):
    kw = {}
    for name, f in _fields(cls).items():
        ann = _ann(f)
        req = _required(f)
        has_def = (getattr(f, "default", None) is not None
                   or getattr(f, "default_factory", MISSING) is not MISSING)
        if not req and has_def and name.lower() not in WANT:
            continue
        if overrides and name in overrides:
            kw[name] = overrides[name]
            continue
        val = auto_fill(ann, name, depth + 1)
        if val is None and not req:
            continue
        kw[name] = val
    try:
        return cls(**kw)
    except Exception:
        for key in list(kw):
            try:
                return cls(**kw)
            except Exception:
                kw.pop(key, None)
        try:
            return cls()
        except Exception:
            return None


def make_instance(cls, depth=0):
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
        val = auto_fill(p.annotation, pname, depth + 1)
        if val is None and isinstance(p.annotation, type) and not _is_model(p.annotation):
            val = make_instance(p.annotation, depth + 1)
        if val is None and pname.lower() in ("path", "db_path", "store_path", "file"):
            val = os.path.join(TMP, "ops-jobs.db")
        kw[pname] = val
    try:
        return cls(**kw)
    except Exception:
        try:
            return cls()
        except Exception:
            return None


# ------------------------------------------------------------------ openminion modules
def load_modules():
    mods = {}
    for name in ("openminion.tools.ops.transports.kubernetes",
                 "openminion.tools.ops.service",
                 "openminion.tools.ops.contracts",
                 "openminion.tools.ops.jobs",
                 "openminion.tools.ops.registry"):
        try:
            mods[name] = importlib.import_module(name)
        except Exception as exc:
            note("import %s: %s" % (name, exc))
    k = mods.get("openminion.tools.ops.transports.kubernetes")
    if k is not None:
        for attr, val in (("WSClient", FakeWSClient), ("CoreV1Api", FakeCoreV1Api)):
            if hasattr(k, attr):
                try:
                    setattr(k, attr, val)
                except Exception:
                    pass
    return mods


MODS = load_modules()
K = MODS.get("openminion.tools.ops.transports.kubernetes")
SVC_MOD = MODS.get("openminion.tools.ops.service")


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
        if cls is RuntimeError:
            return True
    name = type(exc).__name__
    return "RuntimeError" in name or "TransportError" in name or "ToolRuntimeError" in name


def exit_code_of(result):
    if result is None:
        return None
    if isinstance(result, bool):
        return None
    if isinstance(result, int):
        return result
    if isinstance(result, (tuple, list)) and result:
        return exit_code_of(result[0])
    if isinstance(result, dict):
        for name in ("exit_code", "returncode", "return_code", "code", "exit_status"):
            v = result.get(name)
            if isinstance(v, int) and not isinstance(v, bool):
                return v
        return None
    for name in ("exit_code", "returncode", "return_code", "code", "exit_status", "status_code"):
        v = getattr(result, name, None)
        if isinstance(v, int) and not isinstance(v, bool):
            return v
    return None


def timed_out_of(result):
    for name in ("timed_out", "timeout", "timedout", "is_timeout"):
        v = getattr(result, name, None)
        if isinstance(v, bool):
            return v
    if isinstance(result, dict):
        for name in ("timed_out", "timeout"):
            v = result.get(name)
            if isinstance(v, bool):
                return v
    return False


def success_of(result):
    for name in ("success", "succeeded", "ok"):
        v = getattr(result, name, None)
        if isinstance(v, bool):
            return v
    if isinstance(result, dict):
        for name in ("success", "succeeded", "ok"):
            v = result.get(name)
            if isinstance(v, bool):
                return v
    return None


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
        else:
            d = {k: v for k, v in vars(result).items()} if hasattr(result, "__dict__") else {}
        keep = {k: v for k, v in d.items()
                if k in ("exit_code", "returncode", "success", "timed_out", "outcome",
                         "state", "status", "error", "message", "kind", "transport")}
        return "result=" + json.dumps(keep, default=str)[:180]
    except Exception as exc:
        return "result=%r (%s)" % (result, exc)


# ------------------------------------------------------------------ transport layer
def transport_methods():
    if K is None:
        return []
    cls = getattr(K, "KubernetesTransport", None)
    if cls is None:
        return []
    names = [n for n in dir(cls) if not n.startswith("__")]
    prefs = ["execute", "exec", "run", "invoke", "perform", "call", "start", "dispatch"]
    out = []
    for p in prefs:
        for n in names:
            if p in n.lower() and n not in out:
                fn = getattr(cls, n, None)
                if callable(fn) and not isinstance(fn, type):
                    out.append(n)
    return out


def invoke_transport(method_name, request=None):
    cls = getattr(K, "KubernetesTransport")
    method = getattr(cls, method_name)
    sig = inspect.signature(method)
    kwargs = {}
    for pname, p in sig.parameters.items():
        if pname == "self" or p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if request is not None and pname.lower() in ("request", "operation", "operation_request", "op"):
            kwargs[pname] = request
            continue
        if p.default is not inspect.Parameter.empty:
            continue
        val = auto_fill(p.annotation, pname)
        if val is None and isinstance(p.annotation, type) and not _is_model(p.annotation):
            val = make_instance(p.annotation)
        kwargs[pname] = val
    try:
        sig.bind(**kwargs)
    except TypeError as exc:
        raise _BindError("bind %s: %s" % (method_name, exc))
    inst = make_instance(cls)
    if inst is None:
        raise RuntimeError("cannot construct KubernetesTransport")
    return getattr(inst, method_name)(**kwargs)


class _BindError(Exception):
    pass


def transport_call(mode, request=None):
    """Return (status, method, result, exc)."""
    CURRENT["mode"] = mode
    CURRENT["exec_calls"] = 0
    CURRENT["ws_calls"] = 0
    methods = transport_methods()
    if not methods:
        return ("unavailable", None, None, RuntimeError("no exec-like method on KubernetesTransport"))
    last = None
    for m in methods:
        try:
            res = invoke_transport(m, request)
            return ("ok", m, res, None)
        except _BindError as exc:
            last = exc
            continue
        except Exception as exc:
            return ("exc", m, None, exc)
    return ("unavailable", None, None, last or RuntimeError("no usable method"))


# ------------------------------------------------------------------ service layer
POLICY_CALLS = []


def wrap_counters(obj):
    if obj is None:
        return
    for name in list(vars(obj).keys()) if hasattr(obj, "__dict__") else []:
        try:
            attr = getattr(obj, name)
        except Exception:
            continue
        if not callable(attr) or name.startswith("__"):
            continue

        def make(fn, nm):
            def wrapper(*a, **k):
                POLICY_CALLS.append(nm)
                return fn(*a, **k)
            return wrapper

        try:
            setattr(obj, name, make(attr, name))
        except Exception:
            pass


def build_policy():
    try:
        pm = importlib.import_module("openminion.modules.policy.models")
        ps = importlib.import_module("openminion.modules.policy.runtime.service")
    except Exception as exc:
        note("policy import: %s" % exc)
        return None
    ctl_cls = getattr(ps, "PolicyCtl", None)
    cfg_cls = getattr(pm, "PolicyConfig", None)
    if ctl_cls is None:
        return None
    cfg = None
    if cfg_cls is not None:
        overrides = {}
        for name in _fields(cfg_cls):
            low = name.lower()
            if "decision" in low or "outcome" in low or "action" in low or low == "mode":
                overrides[name] = "allow"
            elif "deny" in low:
                overrides[name] = False
            elif "enabled" in low:
                overrides[name] = True
        cfg = build_model(cfg_cls, overrides=overrides)
    ctl = None
    for args in ((cfg,) if cfg is not None else ((),)):
        try:
            ctl = ctl_cls(*args)
            break
        except Exception as exc:
            note("policy ctor %r: %s" % (args, exc))
    if ctl is None:
        try:
            ctl = ctl_cls()
        except Exception as exc:
            note("policy ctor(): %s" % exc)
    wrap_counters(ctl)
    return ctl


def build_service():
    if SVC_MOD is None:
        return None, "openminion.tools.ops.service not importable"
    cls = getattr(SVC_MOD, "OpsService", None)
    if cls is None:
        return None, "OpsService missing"
    policy = build_policy()
    store = None
    registry = None
    try:
        jm = MODS.get("openminion.tools.ops.jobs")
        if jm is not None:
            store = make_instance(getattr(jm, "OperationJobStore"))
    except Exception as exc:
        note("store: %s" % exc)
    try:
        rm = MODS.get("openminion.tools.ops.registry")
        if rm is not None:
            registry = make_instance(getattr(rm, "TargetRegistry"))
    except Exception as exc:
        note("registry: %s" % exc)
    try:
        sig = inspect.signature(cls.__init__)
        names = [p for p in list(sig.parameters)[1:]]
        note("OpsService init: %s" % ",".join(names))
    except Exception as exc:
        note("OpsService sig: %s" % exc)
    kwargs = {}
    for pname, p in list(inspect.signature(cls.__init__).parameters.items())[1:]:
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if p.default is not inspect.Parameter.empty:
            continue
        low = pname.lower()
        val = None
        if "policy" in low and policy is not None:
            val = policy
        elif ("store" in low or "job" in low or "repo" in low) and store is not None:
            val = store
        elif "registry" in low and registry is not None:
            val = registry
        elif isinstance(p.annotation, type):
            val = auto_fill(p.annotation, pname)
            if val is None and not _is_model(p.annotation):
                val = make_instance(p.annotation)
        kwargs[pname] = val
    try:
        svc = cls(**kwargs)
    except Exception as exc:
        note("OpsService(**kwargs): %s" % exc)
        try:
            svc = cls()
        except Exception as exc2:
            return None, "cannot construct OpsService: %s / %s" % (exc, exc2)
    CTX["policy"] = policy
    CTX["store"] = store
    CTX["registry"] = registry
    return svc, "constructed"


def service_method(svc):
    cls = type(svc)
    names = [n for n in dir(cls) if not n.startswith("__")]
    prefs = ["dispatch_operation", "dispatch", "execute", "submit", "invoke", "perform",
             "run", "start", "_dispatch_plan", "_dispatch"]
    for p in prefs:
        for n in names:
            if n.lower() == p or (p in n.lower() and callable(getattr(cls, n, None))):
                return n
    return None


def build_request():
    try:
        cm = MODS.get("openminion.tools.ops.contracts")
        if cm is None:
            return None
        cls = getattr(cm, "OperationRequest", None)
        if cls is None:
            return None
        return build_model(cls)
    except Exception as exc:
        note("request: %s" % exc)
        return None


def service_dispatch(svc, mode, request=None):
    CURRENT["mode"] = mode
    CURRENT["exec_calls"] = 0
    CURRENT["ws_calls"] = 0
    m = service_method(svc)
    if m is None:
        return ("unavailable", None, None, RuntimeError("no dispatch-like method on OpsService"))
    method = getattr(svc, m)
    sig = inspect.signature(method)
    kwargs = {}
    for pname, p in sig.parameters.items():
        if pname == "self" or p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if request is not None and pname.lower() in ("request", "operation", "operation_request", "op"):
            kwargs[pname] = request
            continue
        if p.default is not inspect.Parameter.empty:
            continue
        val = auto_fill(p.annotation, pname)
        if val is None and isinstance(p.annotation, type) and not _is_model(p.annotation):
            val = make_instance(p.annotation)
        kwargs[pname] = val
    try:
        sig.bind(**kwargs)
    except TypeError as exc:
        return ("unavailable", m, None, RuntimeError("bind %s: %s" % (m, exc)))
    try:
        res = method(**kwargs)
        return ("ok", m, res, None)
    except Exception as exc:
        return ("exc", m, None, exc)


# ------------------------------------------------------------------ store inspection
TERMINAL_WORDS = ("succeeded", "success", "failed", "failure", "error", "unknown",
                   "timeout", "timed_out", "cancelled", "canceled", "completed",
                   "finished", "done", "terminal", "nonzero", "exit_nonzero")


def iter_objects(root, max_depth=5):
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


def is_terminal(d):
    for k in ("state", "status", "outcome", "result", "phase", "terminal_state", "disposition"):
        v = d.get(k)
        if v is None:
            continue
        s = str(v).lower()
        if any(w in s for w in TERMINAL_WORDS):
            return True
    return False


def terminal_records(root, needle=None):
    out = []
    for obj in iter_objects(root):
        d = obj_to_dict(obj)
        if not d:
            continue
        try:
            blob = json.dumps(d, default=str).lower()
        except Exception:
            continue
        if needle and needle.lower() not in blob:
            continue
        if is_terminal(d):
            out.append(d)
    return out


def find_registry(svc):
    cands = []
    if CTX.get("registry") is not None:
        cands.append(CTX["registry"])
    for obj in iter_objects(svc, max_depth=2):
        if "registry" in type(obj).__name__.lower():
            cands.append(obj)
    return cands


def active_count(registry):
    if registry is None:
        return -1
    names = [n for n in dir(registry) if "active" in n.lower() or "inflight" in n.lower()]
    for n in names:
        if n.startswith("__"):
            continue
        try:
            v = getattr(registry, n)
        except Exception:
            continue
        if callable(v):
            continue
        if isinstance(v, dict):
            return len(v)
        if isinstance(v, (list, set, tuple)):
            return len(v)
    return -1


# ------------------------------------------------------------------ checks
def c1_version():
    import openminion
    ver = getattr(openminion, "__version__", "unknown")
    try:
        from importlib.metadata import version
        ver = version("openminion")
    except Exception:
        pass
    return True, "openminion %s installed (client=%s)" % (ver, CLIENT_KIND)


def c2_fix_symbol():
    if K is None:
        return False, "kubernetes transport module not importable"
    names = [n for n in dir(K) if "return_code" in n or "returncode" in n]
    has = bool(names)
    return has, "terminal-status reader names in transport module: %s" % (names or "none")


def c3_missing_status():
    status, method, res, exc = transport_call("missing")
    if status == "unavailable":
        return False, "transport exec path unavailable: %s" % exc
    if status == "ok":
        code = exit_code_of(res)
        return False, "missing status produced a result instead of a transport failure: %s" % describe(res)
    if not is_transport_failure(exc):
        return False, "raw %s escaped the transport: %s" % (type(exc).__name__, exc)
    return True, "%s raised %s(%s)" % (method, type(exc).__name__, exc)


def c4_malformed_status():
    status, method, res, exc = transport_call("malformed")
    if status == "unavailable":
        return False, "transport exec path unavailable: %s" % exc
    if status == "ok":
        code = exit_code_of(res)
        return False, "malformed status was silently turned into exit code %r: %s" % (code, describe(res))
    if not is_transport_failure(exc):
        return False, "raw %s escaped the transport: %s" % (type(exc).__name__, exc)
    return True, "%s raised %s(%s)" % (method, type(exc).__name__, exc)


def c5_preserved_cause():
    status, method, res, exc = transport_call("missing")
    if status != "exc" or exc is None:
        return False, "no transport failure raised for missing status (status=%s)" % status
    cause = getattr(exc, "__cause__", None)
    chain = cause_chain(exc)
    if cause is None:
        return False, "transport failure %s has no __cause__ (chain=%s)" % (type(exc).__name__, chain)
    if "TypeError" not in chain:
        return False, "cause chain %s does not preserve the original TypeError" % chain
    return True, "cause chain %s preserved" % chain


def c6_zero_neighbour():
    status, method, res, exc = transport_call("zero")
    if status != "ok":
        return False, "valid exit 0 did not complete normally: %s" % exc
    code = exit_code_of(res)
    if code != 0:
        return False, "valid exit 0 reported as %r: %s" % (code, describe(res))
    return True, "valid exit 0 -> %s" % describe(res)


def c7_nonzero_neighbour():
    status, method, res, exc = transport_call("seven")
    if status != "ok":
        return False, "valid exit 7 did not complete normally: %s" % exc
    code = exit_code_of(res)
    if code != 7:
        return False, "valid exit 7 reported as %r: %s" % (code, describe(res))
    return True, "valid exit 7 -> %s" % describe(res)


def c8_timeout_neighbour():
    status, method, res, exc = transport_call("timeout")
    if status == "exc":
        if type(exc).__name__ in ("TimeoutError", "TimeoutException"):
            return True, "timeout surfaced as %s" % type(exc).__name__
        return False, "timeout path raised %s: %s" % (type(exc).__name__, exc)
    if status != "ok":
        return False, "timeout path unavailable: %s" % exc
    code = exit_code_of(res)
    if code == 124:
        return True, "timeout -> exit code 124 (%s)" % describe(res)
    if timed_out_of(res):
        return True, "timeout flagged via timed_out (%s)" % describe(res)
    return False, "timeout produced exit code %r without a timeout marker: %s" % (code, describe(res))


def _dispatch_pair():
    svc, info = build_service()
    if svc is None:
        return None, info
    CTX_STR["operation_id"] = "probe-op-" + uuid.uuid4().hex[:8]
    req = build_request()
    st, method, res, exc = service_dispatch(svc, "missing", req)
    return (svc, (st, method, res, exc, req)), info


def c9_dispatch_closes_attempt():
    svc, info = _dispatch_pair()
    if svc is None:
        return False, "OpsService unavailable: %s" % info
    st, method, res, exc, req = info
    if st == "unavailable":
        return False, "dispatch path unavailable: %s" % exc
    if st == "exc":
        return False, "%s raised %s(%s) instead of closing the attempt" % (method, type(exc).__name__, exc)
    return True, "%s returned %s" % (method, describe(res))


def c10_once_only_terminal():
    svc, info = _dispatch_pair()
    if svc is None:
        return False, "OpsService unavailable: %s" % info
    st, method, res, exc, req = info
    if st == "exc":
        return False, "dispatch raised %s(%s); no terminal attempt state" % (type(exc).__name__, exc)
    needle = CTX_STR["operation_id"]
    roots = [svc]
    for key in ("store", "registry"):
        if CTX.get(key) is not None:
            roots.append(CTX[key])
    recs = []
    for root in roots:
        recs.extend(terminal_records(root, needle))
    if not recs:
        allrecs = []
        for root in roots:
            allrecs.extend(terminal_records(root, None))
        if len(allrecs) == 1:
            return True, "one terminal record in the job store (op-id not stored on record)"
        return False, "no terminal attempt record persisted (found %d unfiltered)" % len(allrecs)
    if len(recs) != 1:
        return False, "%d terminal records persisted for one attempt (once-only violated)" % len(recs)
    return True, "exactly one terminal record: %s" % json.dumps(
        {k: recs[0].get(k) for k in ("state", "status", "outcome", "exit_code", "error")
         if k in recs[0]}, default=str)[:160]


def c11_active_cleanup():
    svc, info = _dispatch_pair()
    if svc is None:
        return False, "OpsService unavailable: %s" % info
    st, method, res, exc, req = info
    counts = []
    for reg in find_registry(svc):
        c = active_count(reg)
        if c >= 0:
            counts.append(c)
    if not counts:
        return False, "no registry with an active-operation container was found"
    return all(c == 0 for c in counts), "active operation counts after dispatch: %s" % counts


def c12_single_dispatch_no_retry():
    svc, info = _dispatch_pair()
    if svc is None:
        return False, "OpsService unavailable: %s" % info
    st, method, res, exc, req = info
    calls = CURRENT["exec_calls"]
    if calls != 1:
        return False, "kubernetes exec invoked %d times for one dispatch (no automatic retry expected)" % calls
    return True, "kubernetes exec invoked exactly once (ws_client builds=%d)" % CURRENT["ws_calls"]


def c13_policy_consumption():
    svc, info = build_service()
    if svc is None:
        return False, "OpsService unavailable: %s" % info
    CTX_STR["operation_id"] = "probe-op-" + uuid.uuid4().hex[:8]
    req = build_request()
    POLICY_CALLS.clear()
    st_ok, method, res_ok, exc_ok = service_dispatch(svc, "zero", req)
    success_calls = len(POLICY_CALLS)
    CTX_STR["operation_id"] = "probe-op-" + uuid.uuid4().hex[:8]
    req2 = build_request()
    POLICY_CALLS.clear()
    st_bad, method, res_bad, exc_bad = service_dispatch(svc, "missing", req2)
    fail_calls = len(POLICY_CALLS)
    if success_calls == 0 and fail_calls == 0:
        return True, ("no policy/grant dependency is exposed on this dispatch path; "
                      "policy consumption unchanged by the failure (vacuous)")
    if fail_calls > success_calls:
        return False, ("failure path consumed more policy than the success path "
                       "(success=%d failure=%d)" % (success_calls, fail_calls))
    return True, "policy calls: success=%d failure=%d (no extra consumption)" % (success_calls, fail_calls)


def c14_real_cluster():
    import shutil
    import socket
    kube = shutil.which("kubectl")
    has_cfg = bool(os.environ.get("KUBECONFIG") or os.path.exists(os.path.expanduser("~/.kube/config")))
    reachable = False
    try:
        s = socket.create_connection(("127.0.0.1", 6443), timeout=0.4)
        s.close()
        reachable = True
    except Exception:
        reachable = False
    return False, ("no Kubernetes cluster available in this sandbox "
                   "(kubectl=%s kubeconfig=%s api_server=%s); only controlled stream fixtures "
                   "were exercised" % (bool(kube), has_cfg, reachable))


def c99_diagnostics():
    svc, info = build_service()
    return True, "transport methods=%s service=%s notes=%s" % (
        transport_methods()[:4], info, "; ".join(CTX["notes"][:3])[:120])


# ------------------------------------------------------------------ main
run("c1", "The installed release is the published openminion package under test.", c1_version)
run("c2", "The published package contains the PR #798 Kubernetes terminal-status reader.",
    c2_fix_symbol, bug_specific=True)
run("c3", "A missing Kubernetes exec terminal status is turned into an explicit transport failure.",
    c3_missing_status, bug_specific=True)
run("c4", "A malformed Kubernetes exec terminal status is turned into an explicit transport failure and not an invented exit code.",
    c4_malformed_status, bug_specific=True)
run("c5", "The transport failure preserves the original exception cause (TypeError) of the missing status.",
    c5_preserved_cause, bug_specific=True)
run("c6", "A valid zero exit status still completes normally with exit code 0.", c6_zero_neighbour)
run("c7", "A valid nonzero exit status still completes normally with exit code 7.", c7_nonzero_neighbour)
run("c8", "A timing-out Kubernetes exec still yields the timeout outcome (exit code 124).", c8_timeout_neighbour)
run("c9", "Dispatching a Kubernetes exec with a missing terminal status closes the OpsService attempt instead of letting the error escape.",
    c9_dispatch_closes_attempt, bug_specific=True)
run("c10", "The job store persists exactly one terminal record for the failed attempt.",
    c10_once_only_terminal, bug_specific=True)
run("c11", "No active operation is left behind in the target registry after the failed exec.",
    c11_active_cleanup)
run("c12", "The failed dispatch performs a single Kubernetes exec with no automatic retry.",
    c12_single_dispatch_no_retry)
run("c13", "Policy/grant consumption is not increased by the missing-terminal-status failure.",
    c13_policy_consumption)
run("c14", "A real-cluster Kubernetes exec with a missing terminal status closes the attempt.",
    c14_real_cluster, scope="env-missing")
run("c99", "Diagnostic: discovered transport and service entry points.", c99_diagnostics)
print("DONE")

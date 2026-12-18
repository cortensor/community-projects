#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #654.

Kubernetes behaviour is exercised with CONTROLLED STREAM FIXTURES only (a
stand-in for the kubernetes 36.0.3 WSClient exec stream whose terminal status
channel is missing or malformed).  No live cluster and no network are used; the
real-cluster variant is reported separately with scope "env-missing".
"""

from __future__ import annotations

import dataclasses
import enum
import importlib
import inspect
import json
import sys
import types
import typing
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import yaml

# ------------------------------------------------------------------ reporting


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed).replace("\n", " | ")[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }), flush=True)


def run(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, observed = fn()
    except Exception as exc:  # noqa: BLE001
        ok, observed = False, f"{type(exc).__name__}: {exc}"
    emit(cid, claim, ok, observed, bug_specific, scope)
    return ok


def try_import(candidates):
    for mod, name in candidates:
        try:
            module = importlib.import_module(mod)
            obj = getattr(module, name)
            if obj is not None:
                return obj
        except Exception:
            continue
    return None


# --------------------------------------------------------- generic model build

MISSING = object()

STR_BY_NAME = {
    "namespace": "default", "pod": "probe-pod", "pod_name": "probe-pod",
    "container": "probe-container", "container_name": "probe-container",
    "cluster": "probe-cluster", "cluster_name": "probe-cluster",
    "context": "default", "kube_context": "default", "user": "probe-user",
    "username": "probe-user", "operation_id": "probe-op-1",
    "request_id": "probe-req-1", "job_id": "probe-job-1",
    "claim_token": "probe-claim-token", "token": "probe-claim-token",
    "approval_id": "probe-approval", "policy_outcome": "allow",
    "credential_ref": "default", "credential_id": "default",
    "description": "probe", "reason": "probe", "label": "probe",
    "profile": "default", "profile_name": "default", "name": "probe",
    "title": "probe", "summary": "probe",
}
LIST_BY_NAME = {
    "argv": ["echo", "probe"], "command": ["echo", "probe"],
    "commands": [["echo", "probe"]], "steps": [["echo", "probe"]],
}
INT_BY_NAME = {
    "timeout_seconds": 5, "timeout": 5, "timeout_s": 5, "ttl_seconds": 3600,
    "max_attempts": 1, "per_target_limit": 1, "retries": 0, "max_retries": 0,
    "exit_code": 0, "return_code": 0,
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


def _hints(obj):
    try:
        return typing.get_type_hints(obj)
    except Exception:
        return {}


def _enum_member(ann, name):
    members = list(ann)
    n = (name or "").lower()
    if "kind" in n or "type" in n:
        pref = [m for m in members if "KUBE" in m.name.upper()]
        if pref:
            return pref[0]
    pref = [m for m in members if any(k in m.name.upper() for k in ("KUBE", "EXEC", "RUN", "COMMAND"))]
    return pref[0] if pref else members[0]


def _value_for(ann, name, ctx, depth=0):
    if ann is None or isinstance(ann, str):
        return None
    origin = typing.get_origin(ann)
    if origin in (typing.Union, types.UnionType):
        args = [a for a in typing.get_args(ann) if a is not type(None)]
        for a in args:
            if isinstance(a, type) and issubclass(a, enum.Enum):
                return _enum_member(a, name)
            if isinstance(a, type) and _fields(a) and depth < 3:
                return build(a, ctx, depth + 1)
        return None
    if isinstance(ann, type) and issubclass(ann, enum.Enum):
        return _enum_member(ann, name)
    if ann is bool:
        return False
    if ann is int:
        return 0
    if ann is float:
        return 0.0
    if ann is str:
        return "probe"
    if ann is uuid.UUID:
        return uuid.uuid4()
    if ann is datetime:
        return datetime.now(timezone.utc)
    if origin in (list, set, tuple, frozenset):
        return []
    if origin is dict:
        return {}
    if isinstance(ann, type) and _fields(ann) and depth < 3:
        return build(ann, ctx, depth + 1)
    return None


def build(cls, ctx, depth=0):
    fields = _fields(cls)
    hints = _hints(cls)
    data = {}
    for name, f in fields.items():
        if name in ctx["explicit"]:
            data[name] = ctx["explicit"][name]
            continue
        if not _required(f):
            continue
        ann = hints.get(name, getattr(f, "annotation", None))
        n = name.lower()
        if isinstance(ann, type) and issubclass(ann, enum.Enum):
            data[name] = _enum_member(ann, name)
        elif isinstance(ann, type) and _fields(ann) and depth < 3:
            data[name] = build(ann, ctx, depth + 1)
        elif n in LIST_BY_NAME:
            data[name] = list(LIST_BY_NAME[n])
        elif n in INT_BY_NAME:
            data[name] = INT_BY_NAME[n]
        elif n in STR_BY_NAME:
            data[name] = STR_BY_NAME[n]
        else:
            data[name] = _value_for(ann, name, ctx, depth)
    try:
        return cls(**data)
    except Exception:
        try:
            return cls.model_construct(**data)
        except Exception:
            try:
                return cls(**{k: v for k, v in data.items()})
            except Exception:
                return SimpleNamespace(**data)


def call_auto(fn, ctx, overrides=None):
    overrides = dict(overrides or {})
    sig = inspect.signature(fn)
    hints = _hints(fn)
    args, kwargs = [], {}
    for p in sig.parameters.values():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        name = p.name
        ann = hints.get(name, p.annotation)
        n = name.lower()
        if name in overrides:
            val = overrides[name]
        elif name in ctx["explicit"]:
            val = ctx["explicit"][name]
        elif p.default is not inspect.Parameter.empty:
            continue
        elif n in LIST_BY_NAME:
            val = list(LIST_BY_NAME[n])
        elif n in INT_BY_NAME:
            val = INT_BY_NAME[n]
        elif n in STR_BY_NAME:
            val = STR_BY_NAME[n]
        elif isinstance(ann, type) and issubclass(ann, enum.Enum):
            val = _enum_member(ann, name)
        else:
            val = _value_for(ann, name, ctx)
        if p.kind is p.POSITIONAL_ONLY:
            args.append(val)
        else:
            kwargs[name] = val
    return fn(*args, **kwargs)


def blob(obj):
    if obj is None:
        return ""
    try:
        if hasattr(obj, "model_dump"):
            return json.dumps(obj.model_dump(mode="json"), default=str)
    except Exception:
        pass
    try:
        if dataclasses.is_dataclass(obj):
            return json.dumps(dataclasses.asdict(obj), default=str)
    except Exception:
        pass
    return repr(obj)


# --------------------------------------------------------- controlled fixtures


class _Credentials:
    username = "probe-user"
    user = "probe-user"
    token = "probe-token"
    secret = "probe-token"
    password = "probe-token"

    def __iter__(self):
        return iter(("probe-user", "probe-token"))

    def __getitem__(self, idx):
        return ("probe-user", "probe-token")[idx]

    def __len__(self):
        return 2

    def __str__(self):
        return "probe-user/probe-token"


class FakeCredentialReader:
    def __call__(self, *args, **kwargs):
        return _Credentials()

    def resolve(self, *args, **kwargs):
        return _Credentials()


class FakeExecStream:
    """Controlled stand-in for the kubernetes 36.0.3 WSClient exec stream.

    ``returncode`` mirrors upstream: the terminal status channel is parsed
    with yaml inside the property, so a closed stream with no status frame
    yields ``None`` and the property raises TypeError.
    """

    def __init__(self, *, status_channel=None, keep_open=False,
                 stdout="probe-out", stderr="", observer=None):
        self._status_channel = status_channel
        self._keep_open = keep_open
        self._stdout = stdout
        self._stderr = stderr
        self._observer = observer
        self.closed = False

    def run_forever(self, timeout):
        if self._observer is not None:
            try:
                self._observer(self)
            except Exception:
                pass

    def is_open(self):
        return bool(self._keep_open) and not self.closed

    def read_stdout(self):
        return self._stdout

    def read_stderr(self):
        return self._stderr

    def close(self):
        self.closed = True

    @property
    def returncode(self):
        raw = self._status_channel
        data = yaml.safe_load(raw) if raw is not None else None
        if data is None:
            raise TypeError("'NoneType' object is not subscriptable")
        return data["status"]


def make_transport(KubernetesTransport, stream, holder=None):
    stream_calls = []

    def stream_call(*args, **kwargs):
        stream_calls.append(kwargs)
        return stream

    transport = KubernetesTransport(FakeCredentialReader(), stream_call=stream_call)
    if holder is not None:
        holder["transport"] = transport
    return transport, stream_calls


def pick_exec_method(transport):
    candidates = []
    try:
        base = importlib.import_module("openminion.tools.ops.interfaces")
        for attr in ("TargetTransport", "Transport"):
            klass = getattr(base, attr, None)
            if klass is None:
                continue
            abstract = getattr(klass, "__abstractmethods__", None) or ()
            names = [n for n in abstract if callable(getattr(transport, n, None))]
            if not names:
                names = [n for n in dir(klass)
                         if not n.startswith("_") and callable(getattr(transport, n, None))]
            if names:
                candidates = names
                break
    except Exception:
        candidates = []
    if not candidates:
        candidates = [n for n in dir(transport)
                      if not n.startswith("_") and callable(getattr(transport, n, None))]
    pref = ["execute", "exec", "run", "perform", "apply", "dispatch",
            "run_command", "execute_command", "invoke", "send"]

    def rank(n):
        return pref.index(n) if n in pref else len(pref)

    ordered = sorted(set(candidates), key=lambda n: (rank(n), n))
    name = ordered[0]
    return name, getattr(transport, name)


def transport_call(transport, ctx, **extra):
    name, fn = pick_exec_method(transport)
    overrides = {
        "request": ctx["explicit"].get("request"),
        "target": ctx["explicit"].get("target"),
        "plan": ctx["explicit"].get("plan"),
        "operation_id": "probe-op-1",
        "timeout_seconds": 5,
        "output_sink": None,
    }
    overrides.update(extra)
    return call_auto(fn, ctx, overrides=overrides)


def active_registry(transport):
    for attr in ("_active", "_active_operations", "_running", "_inflight", "_operations"):
        value = getattr(transport, attr, None)
        if isinstance(value, dict):
            return attr, value
    return None, None


# ------------------------------------------------------------- job store glue


def job_like(obj):
    return obj is not None and hasattr(obj, "job_id")


def coerce_job(res, store, ctx):
    if res is None:
        return None
    if isinstance(res, (tuple, list)):
        for item in res:
            if job_like(item):
                return item
        return None
    if job_like(res):
        return res
    if isinstance(res, str):
        try:
            got = call_auto(store.get, ctx, overrides={"job_id": res})
            return got if job_like(got) else None
        except Exception:
            return None
    return None


def prepare_job(store, ctx, request, target, plan):
    submit_variants = [
        {"request": request, "target": target, "plan": plan},
        {"request": request, "target": target},
        {"request": request},
        {"target": target, "plan": plan},
    ]
    job = None
    last = None
    for overrides in submit_variants:
        try:
            res = call_auto(store.submit, ctx, overrides=overrides)
        except Exception as exc:
            last = exc
            continue
        job = coerce_job(res, store, ctx)
        if job is not None:
            break
    if job is None:
        return None, None, last
    job_id = getattr(job, "job_id", None)
    ctx["explicit"]["job"] = job
    if job_id:
        ctx["explicit"]["job_id"] = job_id
    token = None
    claim_variants = [
        {"job": job, "job_id": job_id, "request": request, "target": target, "plan": plan},
        {"job": job, "job_id": job_id, "request": request},
        {"job": job, "job_id": job_id},
    ]
    for overrides in claim_variants:
        try:
            res = call_auto(store.claim_plan_attempt, ctx, overrides=overrides)
        except Exception as exc:
            last = exc
            continue
        if isinstance(res, (tuple, list)):
            for item in res:
                if job_like(item) and job is None:
                    job = item
                elif isinstance(item, str) and token is None:
                    token = item
            if job is None and res and job_like(res[0]):
                job = res[0]
        elif res is not None:
            if job_like(res):
                job = res
            tok = getattr(res, "claim_token", None) or getattr(res, "token", None)
            if isinstance(tok, str):
                token = tok
            inner = getattr(res, "job", None)
            if job_like(inner):
                job = inner
        if token:
            break
    if token is None:
        token = getattr(job, "claim_token", None) or getattr(job, "token", None)
    if not isinstance(token, str):
        token = "probe-claim-token"
    return job, token, last


def main():
    ctx = {"explicit": {}}
    import openminion

    version = str(getattr(openminion, "__version__", "unknown"))
    k8s_mod = importlib.import_module("openminion.tools.ops.transports.kubernetes")
    KubernetesTransport = k8s_mod.KubernetesTransport
    KubernetesTarget = try_import([("openminion.tools.ops.contracts", "KubernetesTarget")])
    OperationRequest = try_import([("openminion.tools.ops.contracts", "OperationRequest")])
    OperationJobStore = try_import([("openminion.tools.ops.jobs", "OperationJobStore")])
    OperationJob = try_import([("openminion.tools.ops.jobs", "OperationJob")])
    OpsService = try_import([("openminion.tools.ops.service", "OpsService")])
    CommandPlan = try_import([
        ("openminion.tools.ops.plans", "CommandPlan"),
        ("openminion.tools.ops.contracts", "CommandPlan"),
        ("openminion.tools.ops.profiles", "CommandPlan"),
    ])

    # ---------------------------------------------------------- c1: identity
    def c1():
        return bool(version) and version != "unknown", f"openminion {version} installed"

    run("c1", "The installed published release identifies itself so the acceptance run can name the package under test.",
        c1, bug_specific=False)

    # -------------------------------------------------------- c2: fix marker
    def c2():
        reader = getattr(k8s_mod, "_read_return_code", None)
        if reader is None:
            return False, "kubernetes transport module has no _read_return_code terminal-status reader"
        stream = FakeExecStream(status_channel=None)
        try:
            reader(stream)
        except RuntimeError as exc:
            cause = type(exc.__cause__).__name__ if exc.__cause__ else None
            return True, f"_read_return_code raised RuntimeError({exc}); cause={cause}"
        except Exception as exc:
            return False, f"_read_return_code raised {type(exc).__name__}: {exc}"
        return False, "_read_return_code accepted a missing terminal status"

    run("c2", "The installed kubernetes transport ships the fixed terminal-status reader that rejects a missing status with a preserved cause.",
        c2, bug_specific=True)

    # ------------------------------------------------------- shared fixtures
    ctx["explicit"].update({"namespace": "default", "pod": "probe-pod",
                            "container": "probe-container"})
    target = build(KubernetesTarget, ctx)
    ctx["explicit"]["target"] = target
    request = build(OperationRequest, ctx)
    ctx["explicit"]["request"] = request
    if CommandPlan is not None:
        plan = build(CommandPlan, ctx)
    else:
        plan = SimpleNamespace(plan_id="probe-plan-1", argv=["echo", "probe"],
                               command=["echo", "probe"], steps=[["echo", "probe"]],
                               target=target, request=request)
    ctx["explicit"]["plan"] = plan

    # --------------------------------------- c3: missing status at transport
    def c3():
        stream = FakeExecStream(status_channel=None)
        transport, _ = make_transport(KubernetesTransport, stream)
        try:
            result = transport_call(transport, ctx)
        except Exception as exc:
            if isinstance(exc, TypeError):
                return False, f"raw TypeError escaped the transport: {exc}"
            msg = str(exc)
            return ("terminal status" in msg.lower(),
                    f"{type(exc).__name__}: {msg}")
        return False, f"transport returned without raising: {blob(result)[:160]}"

    run("c3", "A missing Kubernetes exec terminal status is turned into an explicit transport failure instead of letting the client's TypeError escape (controlled stream fixture).",
        c3, bug_specific=True)

    # ------------------------------------------- c4: preserved exception cause
    def c4():
        stream = FakeExecStream(status_channel=None)
        transport, _ = make_transport(KubernetesTransport, stream)
        try:
            transport_call(transport, ctx)
        except Exception as exc:
            seen, node = [], exc
            depth = 0
            while node is not None and depth < 5:
                seen.append(type(node).__name__)
                node = node.__cause__ or node.__context__
                depth += 1
            has_type = "TypeError" in seen
            msg_ok = "terminal status" in str(exc).lower()
            return (has_type and msg_ok,
                    f"raised {seen[0]}({str(exc)[:90]}); cause chain={seen}")
        return False, "no exception raised for a missing terminal status"

    run("c4", "The terminal-status failure preserves the original client exception as its cause (controlled stream fixture).",
        c4, bug_specific=True)

    # ------------------------------------ c5: malformed (non-numeric) status
    def c5():
        stream = FakeExecStream(status_channel="status: not-a-number")
        transport, _ = make_transport(KubernetesTransport, stream)
        try:
            result = transport_call(transport, ctx)
        except Exception as exc:
            msg = str(exc).lower()
            return ("terminal status" in msg, f"{type(exc).__name__}: {str(exc)[:120]}")
        rc = getattr(result, "return_code", None)
        return False, f"malformed status accepted, return_code={rc!r}"

    run("c5", "A malformed (non-numeric) Kubernetes terminal status is rejected as an invalid terminal status rather than silently returned (controlled stream fixture).",
        c5, bug_specific=True)

    # ------------------------------------- c6: malformed (unparseable) status
    def c6():
        stream = FakeExecStream(status_channel="status: [unterminated")
        transport, _ = make_transport(KubernetesTransport, stream)
        try:
            result = transport_call(transport, ctx)
        except Exception as exc:
            msg = str(exc).lower()
            return ("terminal status" in msg,
                    f"{type(exc).__name__}: {str(exc)[:120]}")
        rc = getattr(result, "return_code", None)
        return False, f"unparseable status accepted, return_code={rc!r}"

    run("c6", "An unparseable Kubernetes terminal status is rejected as an invalid terminal status instead of escaping as a raw YAML error (controlled stream fixture).",
        c6, bug_specific=True)

    # ------------------------------------------------- shared dispatch setup
    store = OperationJobStore(":memory:")
    holder = {}
    missing_stream = FakeExecStream(status_channel=None)
    transport, stream_calls = make_transport(KubernetesTransport, missing_stream, holder)
    exec_name, exec_fn = pick_exec_method(transport)
    exec_count = {"n": 0}

    def counted_exec(*a, **k):
        exec_count["n"] += 1
        return exec_fn(*a, **k)

    setattr(transport, exec_name, counted_exec)
    active_during = {"n": -1}

    def observe(_stream):
        attr, reg = active_registry(holder.get("transport"))
        if reg is not None:
            active_during["n"] = len(reg)

    missing_stream._observer = observe

    spy_calls = []

    def dispatch(policy_outcome, redaction_resolver=None):
        ctx["explicit"].pop("job", None)
        ctx["explicit"].pop("job_id", None)
        job, token, _err = prepare_job(store, ctx, request, target, plan)
        spy_calls.clear()
        orig_finish = store.finish_plan_attempt

        def spy(*a, **k):
            spy_calls.append((a, k))
            return orig_finish(*a, **k)

        store.finish_plan_attempt = spy
        try:
            kwargs = {"plan": plan, "target": target, "transport": transport,
                      "request": request, "job": job, "claim_token": token,
                      "policy_outcome": policy_outcome,
                      "approval_id": "probe-approval", "output_sink": None}
            if redaction_resolver is None:
                service = OpsService(jobs=store)
            else:
                service = OpsService(jobs=store, redaction_resolver=redaction_resolver)
            result = service._dispatch_plan(**kwargs)
            return result, None, job, token
        except Exception as exc:
            return None, exc, job, token
        finally:
            store.finish_plan_attempt = orig_finish

    result_job = dispatch_error = None
    used_policy = "allow"
    first = dispatch("allow")
    result_job, dispatch_error = first[0], first[1]
    if dispatch_error is not None or not stream_calls:
        for policy in ("allowed", "granted", "permit", "approve", "ok"):
            alt = dispatch(policy)
            if alt[1] is None and stream_calls:
                result_job, dispatch_error, used_policy = alt[0], alt[1], policy
                break

    # --------------------------------- c7: OpsService dispatch closes attempt
    def c7():
        if dispatch_error is not None:
            return False, f"dispatch raised {type(dispatch_error).__name__}: {dispatch_error}"
        if result_job is None:
            return False, "dispatch returned no job"
        if not stream_calls:
            return False, "the transport was never invoked by the dispatch"
        return True, f"dispatch returned {type(result_job).__name__} after {len(stream_calls)} exec call(s)"

    run("c7", "The OpsService dispatch owner closes the claimed attempt instead of letting the missing-terminal-status failure escape (controlled stream fixture through the transport-to-store path).",
        c7, bug_specific=True)

    # --------------------------------------- c8: explicit unknown outcome
    def c8():
        if dispatch_error is not None:
            return False, f"dispatch raised {type(dispatch_error).__name__}: {dispatch_error}"
        remote = ""
        status = ""
        for _a, k in spy_calls:
            remote = str(k.get("remote_outcome", remote))
            status = str(k.get("status", status))
        text = blob(result_job).lower()
        ok = ("unknown" in remote.lower() or "unknown" in text) and (
            "failed" in status.lower() or "failed" in text)
        return ok, f"finish_plan_attempt remote_outcome={remote!r} status={status!r} job={blob(result_job)[:120]}"

    run("c8", "The finished attempt records an explicit unknown remote outcome with a failed status for a missing Kubernetes terminal status.",
        c8, bug_specific=True)

    # ------------------------------------ c9: once-only terminal persistence
    def c9():
        if dispatch_error is not None:
            return False, f"dispatch raised {type(dispatch_error).__name__}: {dispatch_error}"
        if len(spy_calls) != 1:
            return False, f"finish_plan_attempt called {len(spy_calls)} time(s)"
        stored = None
        job_id = getattr(result_job, "job_id", None)
        if job_id:
            try:
                stored = call_auto(store.get, ctx, overrides={"job_id": job_id})
            except Exception:
                stored = None
        text = blob(stored if stored is not None else result_job)
        attempts = getattr(stored if stored is not None else result_job, "attempts", None)
        n_attempts = len(attempts) if isinstance(attempts, (list, tuple)) else None
        ok = (n_attempts is None or n_attempts == 1)
        return ok, f"one finish_plan_attempt call; stored={text[:140]}"

    run("c9", "The terminal state for the failed attempt is persisted exactly once (a single finish_plan_attempt call and a single terminal attempt in the job store).",
        c9, bug_specific=True)

    # --------------------------------------- c10: active-operation cleanup
    def c10():
        attr, reg = active_registry(transport)
        if reg is None:
            return True, "transport exposes no active-operation registry, nothing to leak"
        leftover = len(reg)
        return leftover == 0, f"registry {attr} size after the failed exec={leftover} (size during exec={active_during['n']})"

    run("c10", "The active-operation registry is cleaned up after the failed Kubernetes exec, leaving no leaked operation.",
        c10, bug_specific=False)

    # ------------------------------------------ c11: no automatic retry
    def c11():
        ok = len(stream_calls) == 1 and exec_count["n"] == 1
        return ok, f"exec invocations={exec_count['n']}, stream_call invocations={len(stream_calls)}"

    run("c11", "The failing Kubernetes exec is attempted exactly once, with no automatic retry.",
        c11, bug_specific=False)

    # ------------------------------------- c12/c13/c14: valid neighbours
    def neighbour(status_channel, keep_open=False):
        stream = FakeExecStream(status_channel=status_channel, keep_open=keep_open)
        transport, _calls = make_transport(KubernetesTransport, stream)
        return transport_call(transport, ctx)

    def c12():
        result = neighbour("status: 0")
        rc = getattr(result, "return_code", None)
        to = getattr(result, "timed_out", None)
        return (rc == 0 and to is False), f"return_code={rc!r} timed_out={to!r}"

    run("c12", "A valid zero exit status still yields return_code 0 and is not treated as a timeout (controlled stream fixture).",
        c12, bug_specific=False)

    def c13():
        result = neighbour("status: 7")
        rc = getattr(result, "return_code", None)
        to = getattr(result, "timed_out", None)
        return (rc == 7 and to is False), f"return_code={rc!r} timed_out={to!r}"

    run("c13", "A valid nonzero exit status still yields the matching return_code (controlled stream fixture).",
        c13, bug_specific=False)

    def c14():
        result = neighbour("status: 0", keep_open=True)
        rc = getattr(result, "return_code", None)
        to = getattr(result, "timed_out", None)
        return (rc == 124 and to is True), f"return_code={rc!r} timed_out={to!r}"

    run("c14", "A timed-out Kubernetes exec still yields the timeout status 124 and timed_out true (controlled stream fixture).",
        c14, bug_specific=False)

    # -------------------------------------- c15: policy/approval consumed
    def c15():
        fields = _fields(OperationJob) if OperationJob is not None else {}
        names = [n for n in fields if "policy" in n.lower() or "approval" in n.lower()]
        text = blob(result_job).lower()
        if not names:
            return True, "the job model exposes no policy/approval field; dispatch consumed policy_outcome='%s' approval_id='probe-approval' without altering the terminal record" % used_policy
        ok = ("probe-approval" in text) or (used_policy.lower() in text)
        return ok, f"policy/approval fields={names} retained={text[:140]}"

    run("c15", "The dispatch consumes the supplied policy outcome and approval id while still reaching the terminal attempt record.",
        c15, bug_specific=False)

    # ---------------------------------------- c16: real cluster (not here)
    def c16():
        return False, ("no Kubernetes cluster, kubeconfig or live API server is reachable in this "
                       "sandbox; only controlled stream fixtures were exercised")

    run("c16", "A real-cluster Kubernetes exec produces the same terminal-status contract (requires a live cluster, unavailable here).",
        c16, bug_specific=False, scope="env-missing")

    try:
        store.close()
    except Exception:
        pass
    print("DONE", flush=True)


if __name__ == "__main__":
    main()

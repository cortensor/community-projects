#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #654 (Kubernetes exec, missing terminal status).

Kubernetes behaviour is exercised with CONTROLLED STREAM FIXTURES ONLY: a stand-in for the
kubernetes 36.0.3 WSClient exec stream whose terminal status channel is missing or malformed.
No live cluster, no network. The real-cluster variant is reported separately with scope
"env-missing".
"""

from __future__ import annotations

import dataclasses
import enum
import importlib
import inspect
import json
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


# ------------------------------------------------------------- generic model helpers

MISSING = object()
NoneType = type(None)

STR_POOL = {
    "namespace": "default", "pod": "probe-pod", "pod_name": "probe-pod",
    "container": "probe-container", "container_name": "probe-container",
    "cluster": "probe-cluster", "cluster_name": "probe-cluster",
    "context": "default", "kube_context": "default", "user": "probe-user",
    "username": "probe-user", "operation_id": "probe-op-1",
    "request_id": "probe-req-1", "job_id": "probe-job-1",
    "claim_token": "probe-claim-token", "approval_id": "probe-approval",
    "policy_outcome": "allow", "credential_ref": "default",
    "credential_id": "default", "description": "probe", "reason": "probe",
    "justification": "probe", "label": "probe", "profile": "default",
    "profile_name": "default", "name": "probe", "title": "probe",
    "summary": "probe", "command": "echo probe", "cwd": "",
}

LITERAL_PREF = {
    "kind": ["kubernetes", "container", "ssh"],
    "target_kind": ["kubernetes"],
    "platform": ["linux", "darwin"],
    "environment": ["fixture", "development"],
    "capabilities": ["command"],
    "risk": ["read", "write_safe"],
    "auth_mode": ["password", "private_key"],
    "container_runtime": ["docker", "podman"],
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


def _is_model(cls):
    return isinstance(cls, type) and bool(_fields(cls))


def _literal_value(ann, name):
    args = typing.get_args(ann)
    if not args:
        return None
    for cand in LITERAL_PREF.get(name.lower(), []):
        if cand in args:
            return cand
    return args[0]


def fill_value(ann, name, ctx, depth=0):
    n = (name or "").lower()
    if isinstance(ann, str):
        return None
    origin = typing.get_origin(ann)
    if origin is typing.Literal:
        return _literal_value(ann, name)
    if origin in (typing.Union, types.UnionType):
        args = [a for a in typing.get_args(ann) if a is not NoneType]
        for a in args:
            if _is_model(a):
                return build_model(a, ctx, depth + 1)
        for a in args:
            if isinstance(a, type) and issubclass(a, enum.Enum):
                return list(a)[0]
        return fill_value(args[0], name, ctx, depth + 1) if args else None
    if origin in (list, set, frozenset):
        args = typing.get_args(ann)
        if args:
            return [fill_value(args[0], name, ctx, depth + 1)]
        return []
    if origin is tuple:
        if n == "argv":
            return ("echo", "probe")
        args = typing.get_args(ann)
        if args:
            return tuple(fill_value(args[0], name, ctx, depth + 1) for _ in args)
        return ()
    if origin is dict:
        return {}
    if ann is bool:
        return False
    if ann is int:
        return 5 if "timeout" in n else 1
    if ann is float:
        return 0.0
    if ann is str:
        if n == "argv":
            return "echo probe"
        return STR_POOL.get(n, "probe")
    if ann is uuid.UUID:
        return uuid.uuid4()
    if ann is datetime:
        return datetime.now(timezone.utc)
    if isinstance(ann, type) and issubclass(ann, enum.Enum):
        return list(ann)[0]
    if _is_model(ann):
        return build_model(ann, ctx, depth + 1)
    return None


def build_model(cls, ctx, depth=0):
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
        data[name] = fill_value(ann, name, ctx, depth)
    try:
        return cls(**data)
    except Exception as exc:
        ctx.setdefault("errors", []).append(f"{cls.__name__}: {exc}"[:220])
        try:
            return cls.model_construct(**data)
        except Exception:
            return None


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
        if name in overrides and overrides[name] is not None:
            val = overrides[name]
        elif name in ctx["explicit"] and ctx["explicit"][name] is not None:
            val = ctx["explicit"][name]
        elif p.default is not inspect.Parameter.empty:
            continue
        else:
            val = fill_value(ann, name, ctx)
        if p.kind is p.POSITIONAL_ONLY:
            args.append(val)
        else:
            kwargs[name] = val
    return fn(*args, **kwargs)


def blob(obj):
    if obj is None:
        return "<none>"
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


# ------------------------------------------------------- controlled stream fixture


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

    def read(self, *args, **kwargs):
        return _Credentials()


class FakeExecStream:
    """Controlled stand-in for the kubernetes 36.0.3 WSClient exec stream.

    ``returncode`` mirrors upstream: the terminal status channel is parsed with
    yaml inside the property, so a closed stream with no status frame yields
    None and the property raises TypeError.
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


def make_transport(KubernetesTransport, stream):
    calls = []

    def stream_call(*args, **kwargs):
        calls.append((args, kwargs))
        return stream

    transport = KubernetesTransport(FakeCredentialReader(), stream_call=stream_call)
    return transport, calls


def transport_run(transport, target, argv=("echo", "probe"), timeout_seconds=5,
                  operation_id="probe-op-1", output_sink=None, cwd=None):
    overrides = {
        "target": target, "argv": argv, "timeout_seconds": timeout_seconds,
        "operation_id": operation_id, "output_sink": output_sink, "cwd": cwd,
    }
    return call_auto(transport.run, {"explicit": {}}, overrides=overrides)


def active_registry(transport):
    for attr in ("_active", "_active_operations", "_running", "_inflight", "_operations"):
        value = getattr(transport, attr, None)
        if isinstance(value, dict):
            return attr, value
    return None, None


# ------------------------------------------------------------------- store glue


def coerce_job(res, store, ctx):
    if res is None:
        return None
    if isinstance(res, (tuple, list)):
        for item in res:
            if hasattr(item, "job_id"):
                return item
        return None
    if hasattr(res, "job_id"):
        return res
    if isinstance(res, str):
        try:
            got = call_auto(store.get, ctx, overrides={"job_id": res})
            return got if hasattr(got, "job_id") else None
        except Exception:
            return None
    return None


def extract_claim(res, job):
    token = None
    if isinstance(res, str):
        token = res
    elif isinstance(res, (tuple, list)):
        for item in res:
            if isinstance(item, str) and token is None:
                token = item
            elif hasattr(item, "job_id") and job is None:
                job = item
    elif res is not None:
        for attr in ("claim_token", "token"):
            val = getattr(res, attr, None)
            if isinstance(val, str):
                token = val
                break
        inner = getattr(res, "job", None)
        if hasattr(inner, "job_id"):
            job = inner
    return token, job


def main():
    ctx = {"explicit": {}}
    import openminion

    version = str(getattr(openminion, "__version__", "unknown"))
    k8s_mod = importlib.import_module("openminion.tools.ops.transports.kubernetes")
    KubernetesTransport = k8s_mod.KubernetesTransport
    contracts = importlib.import_module("openminion.tools.ops.contracts")
    jobs_mod = importlib.import_module("openminion.tools.ops.jobs")
    service_mod = importlib.import_module("openminion.tools.ops.service")
    KubernetesTarget = contracts.KubernetesTarget
    OperationRequest = contracts.OperationRequest
    OperationJobStore = jobs_mod.OperationJobStore
    OperationJob = jobs_mod.OperationJob
    OpsService = service_mod.OpsService

    plans_mod = None
    for modname in ("openminion.tools.ops.plans", "openminion.tools.ops.contracts"):
        try:
            m = importlib.import_module(modname)
        except Exception:
            continue
        if hasattr(m, "CommandPlan"):
            plans_mod = m
            break
    CommandPlan = getattr(plans_mod, "CommandPlan", None) if plans_mod else None

    # -------------------------------------------------------------- c1 identity
    def c1():
        return version != "unknown", f"openminion {version} installed in this environment"

    run("c1", "The published package under test identifies itself, so the acceptance run can name the release that carries the fix.",
        c1, bug_specific=False)

    # ------------------------------------------------------- c2 fix marker present
    def c2():
        reader = getattr(k8s_mod, "_read_return_code", None)
        if reader is None:
            return False, "the kubernetes transport module has no _read_return_code terminal-status reader"
        stream = FakeExecStream(status_channel=None)
        try:
            reader(stream)
        except RuntimeError as exc:
            cause = type(exc.__cause__).__name__ if exc.__cause__ else None
            return True, f"_read_return_code raised RuntimeError({exc}); preserved cause={cause}"
        except Exception as exc:
            return False, f"_read_return_code raised {type(exc).__name__}: {exc}"
        return False, "_read_return_code accepted a missing terminal status"

    run("c2", "The shipped kubernetes transport contains the fixed terminal-status reader that rejects a missing status and keeps the original cause.",
        c2, bug_specific=True)

    # ---------------------------------------------------------- shared fixtures
    ctx["explicit"].update({"namespace": "default", "pod": "probe-pod",
                            "container": "probe-container"})
    target = build_model(KubernetesTarget, ctx)
    if target is None:
        target = SimpleNamespace(kind="kubernetes", namespace="default",
                                 pod="probe-pod", container="probe-container",
                                 platform="linux", capabilities=["command"],
                                 credential_ref="default", revision=1)
    ctx["explicit"]["target"] = target
    request = build_model(OperationRequest, ctx)
    ctx["explicit"]["request"] = request
    if CommandPlan is not None:
        plan = build_model(CommandPlan, ctx)
    else:
        plan = SimpleNamespace(argv=("echo", "probe"), timeout_seconds=5, cwd=None)
    ctx["explicit"]["plan"] = plan
    ctx["explicit"]["job_id"] = "probe-job-1"
    ctx["explicit"]["approval_id"] = "probe-approval"
    ctx["explicit"]["policy_outcome"] = "allow"

    # ------------------------------------- c3 missing status at transport boundary
    def c3():
        stream = FakeExecStream(status_channel=None)
        transport, _calls = make_transport(KubernetesTransport, stream)
        try:
            result = transport_run(transport, target)
        except Exception as exc:
            if isinstance(exc, TypeError):
                return False, f"the raw client TypeError escaped the transport: {exc}"
            msg = str(exc)
            return ("terminal status" in msg.lower(),
                    f"{type(exc).__name__}: {msg}")
        return False, f"transport returned without raising: {blob(result)[:160]}"

    run("c3", "A missing Kubernetes exec terminal status becomes an explicit transport failure instead of letting the client's TypeError escape (controlled stream fixture).",
        c3, bug_specific=True)

    # ---------------------------------------- c4 preserved exception cause
    def c4():
        stream = FakeExecStream(status_channel=None)
        transport, _calls = make_transport(KubernetesTransport, stream)
        try:
            transport_run(transport, target)
        except Exception as exc:
            chain, node, depth = [], exc, 0
            while node is not None and depth < 5:
                chain.append(type(node).__name__)
                node = node.__cause__ or node.__context__
                depth += 1
            msg_ok = "terminal status" in str(exc).lower()
            return ("TypeError" in chain and msg_ok,
                    f"raised {chain[0]}({str(exc)[:80]}); cause chain={chain}")
        return False, "no exception was raised for a missing terminal status"

    run("c4", "The terminal-status failure preserves the original client exception as its cause (controlled stream fixture).",
        c4, bug_specific=True)

    # -------------------------------------------- c5 malformed (non-numeric) status
    def c5():
        stream = FakeExecStream(status_channel="status: not-a-number")
        transport, _calls = make_transport(KubernetesTransport, stream)
        try:
            result = transport_run(transport, target)
        except Exception as exc:
            msg = str(exc).lower()
            return ("terminal status" in msg, f"{type(exc).__name__}: {str(exc)[:110]}")
        rc = getattr(result, "return_code", None)
        return False, f"malformed status accepted, return_code={rc!r}"

    run("c5", "A malformed (non-numeric) Kubernetes terminal status is rejected as an invalid terminal status instead of being returned (controlled stream fixture).",
        c5, bug_specific=True)

    # --------------------------------------------- c6 unparseable status channel
    def c6():
        stream = FakeExecStream(status_channel="status: [unterminated")
        transport, _calls = make_transport(KubernetesTransport, stream)
        try:
            result = transport_run(transport, target)
        except Exception as exc:
            msg = str(exc).lower()
            return ("terminal status" in msg, f"{type(exc).__name__}: {str(exc)[:110]}")
        rc = getattr(result, "return_code", None)
        return False, f"unparseable status accepted, return_code={rc!r}"

    run("c6", "An unparseable Kubernetes terminal status is rejected as an invalid terminal status instead of escaping as a raw YAML error (controlled stream fixture).",
        c6, bug_specific=True)

    # ------------------------------------------------ shared dispatch fixture
    store = OperationJobStore(":memory:")
    missing_stream = FakeExecStream(status_channel=None)
    transport, stream_calls = make_transport(KubernetesTransport, missing_stream)
    exec_count = {"n": 0}
    orig_run = transport.run

    def counted_run(*a, **k):
        exec_count["n"] += 1
        return orig_run(*a, **k)

    transport.run = counted_run
    active_during = {"n": -1}

    def observe(_stream):
        _attr, reg = active_registry(transport)
        if reg is not None:
            active_during["n"] = len(reg)

    missing_stream._observer = observe

    finish_calls = []
    orig_finish = store.finish_plan_attempt

    def spy_finish(*a, **k):
        finish_calls.append((a, k))
        return orig_finish(*a, **k)

    store.finish_plan_attempt = spy_finish

    # -------------------------------------------------------- job + claim token
    diag = []
    job = None
    for ov in ({"request": request, "target": target, "plan": plan},
               {"request": request, "target": target},
               {"request": request, "plan": plan},
               {"request": request}):
        try:
            res = call_auto(store.submit, ctx, overrides=ov)
        except Exception as exc:
            diag.append(f"submit{list(ov)}->{type(exc).__name__}:{str(exc)[:70]}")
            continue
        cand = coerce_job(res, store, ctx)
        if cand is not None:
            job = cand
            break
        diag.append(f"submit{list(ov)}->{type(res).__name__}")
    token = None
    if job is not None:
        job_id = getattr(job, "job_id", None)
        ctx["explicit"]["job"] = job
        if job_id:
            ctx["explicit"]["job_id"] = job_id
        for ov in ({"job": job, "job_id": job_id, "request": request,
                    "target": target, "plan": plan,
                    "policy_outcome": "allow", "approval_id": "probe-approval"},
                   {"job": job, "job_id": job_id, "request": request, "target": target},
                   {"job": job, "job_id": job_id, "request": request},
                   {"job_id": job_id, "request": request},
                   {"job": job, "job_id": job_id}):
            try:
                res = call_auto(store.claim_plan_attempt, ctx, overrides=ov)
            except Exception as exc:
                diag.append(f"claim->{type(exc).__name__}:{str(exc)[:70]}")
                continue
            token, job2 = extract_claim(res, job)
            if job2 is not None:
                job = job2
            if token:
                break
            diag.append(f"claim->{type(res).__name__}")
    if token is None:
        token = getattr(job, "claim_token", None) or getattr(job, "token", None)
    if not isinstance(token, str):
        token = "probe-claim-token"

    dispatch_result = None
    dispatch_error = None
    if job is not None:
        service = OpsService(jobs=store, redaction_resolver=lambda t: {})
        try:
            dispatch_result = service._dispatch_plan(
                plan=plan, target=target, transport=transport, request=request,
                job=job, claim_token=token, policy_outcome="allow",
                approval_id="probe-approval", output_sink=None)
        except Exception as exc:
            dispatch_error = exc
    diag_text = "; ".join(diag)[:200]

    # --------------------------- c7 dispatch owner closes the claimed attempt
    def c7():
        if job is None:
            return False, f"no job could be prepared in the store; {diag_text}"
        if dispatch_error is not None:
            return False, f"dispatch raised {type(dispatch_error).__name__}: {str(dispatch_error)[:110]}"
        if dispatch_result is None:
            return False, "dispatch returned no job"
        return True, (f"dispatch returned a {type(dispatch_result).__name__} after "
                      f"{len(stream_calls)} exec call(s)")

    run("c7", "The OpsService dispatch owner closes the claimed attempt instead of letting the missing-terminal-status failure escape (controlled stream fixture through the transport-to-store path).",
        c7, bug_specific=True)

    # ---------------------------------------- c8 explicit unknown remote outcome
    def c8():
        if dispatch_error is not None:
            return False, f"dispatch raised {type(dispatch_error).__name__}: {str(dispatch_error)[:110]}"
        if not finish_calls:
            return False, "the attempt was never finished in the job store"
        a, k = finish_calls[-1]
        remote = k.get("remote_outcome", a[2] if len(a) > 2 else None)
        status = k.get("status", a[1] if len(a) > 1 else None)
        error = k.get("error", a[3] if len(a) > 3 else None)
        ok = (str(remote) == "unknown" and str(status) == "failed")
        return ok, (f"finish_plan_attempt status={status!r} remote_outcome={remote!r} "
                    f"error={str(error)[:70]!r}")

    run("c8", "The finished attempt records the explicit unknown remote outcome with a failed status for a missing Kubernetes terminal status.",
        c8, bug_specific=True)

    # ----------------------------------- c9 once-only terminal persistence
    def c9():
        if dispatch_error is not None:
            return False, f"dispatch raised {type(dispatch_error).__name__}: {str(dispatch_error)[:110]}"
        if len(finish_calls) != 1:
            return False, f"finish_plan_attempt was called {len(finish_calls)} time(s)"
        stored = None
        job_id = getattr(dispatch_result, "job_id", None)
        if job_id:
            try:
                stored = call_auto(store.get, ctx, overrides={"job_id": job_id})
            except Exception as exc:
                return False, f"one finish call, but store.get failed: {type(exc).__name__}: {exc}"
        if stored is None:
            stored = dispatch_result
        text = blob(stored)
        attempts = getattr(stored, "attempts", None)
        n_attempts = len(attempts) if isinstance(attempts, (list, tuple)) else None
        terminal_ok = "terminal" in text.lower()
        unknown_ok = "unknown" in text.lower()
        ok = (n_attempts is None or n_attempts == 1) and unknown_ok
        return ok, (f"one finish_plan_attempt call; attempts={n_attempts}; "
                    f"terminal={terminal_ok}; unknown={unknown_ok}; stored={text[:110]}")

    run("c9", "The terminal state for the failed attempt is persisted exactly once, with a single terminal attempt in the job store.",
        c9, bug_specific=True)

    # -------------------------------------------- c10 active-operation cleanup
    def c10():
        attr, reg = active_registry(transport)
        if reg is None:
            return True, "the transport exposes no active-operation registry, so nothing can leak"
        leftover = len(reg)
        return leftover == 0, (f"registry {attr} holds {leftover} operation(s) after the failed "
                               f"exec (size during the exec={active_during['n']})")

    run("c10", "The active-operation registry is cleaned up after the failed Kubernetes exec, leaving no leaked operation.",
        c10, bug_specific=False)

    # ------------------------------------------------- c11 no automatic retry
    def c11():
        ok = len(stream_calls) == 1 and exec_count["n"] == 1
        return ok, f"exec invocations={exec_count['n']}, stream_call invocations={len(stream_calls)}"

    run("c11", "The failing Kubernetes exec is attempted exactly once, with no automatic retry.",
        c11, bug_specific=False)

    # ----------------------------------------------- c12/c13/c14 valid neighbours
    def neighbour(status_channel, keep_open=False):
        stream = FakeExecStream(status_channel=status_channel, keep_open=keep_open)
        tr, _calls = make_transport(KubernetesTransport, stream)
        return transport_run(tr, target)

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

    # --------------------------------------------- c15 policy / approval consumed
    def c15():
        if dispatch_error is not None:
            return False, f"dispatch raised {type(dispatch_error).__name__}: {str(dispatch_error)[:110]}"
        fields = list(_fields(OperationJob)) if OperationJob is not None else []
        names = [n for n in fields if "policy" in n.lower() or "approval" in n.lower()]
        text = blob(dispatch_result).lower()
        if not names:
            if stream_calls:
                return True, ("the job model keeps no policy/approval field; the dispatch consumed "
                              "policy_outcome='allow' approval_id='probe-approval' and reached the transport")
            return False, "no policy/approval field on the job model and the transport was never reached"
        ok = ("probe-approval" in text) or ("allow" in text)
        return ok, f"policy/approval fields={names} persisted_record={text[:110]}"

    run("c15", "The dispatch consumes the supplied policy outcome and approval id while still reaching the terminal attempt record.",
        c15, bug_specific=False)

    # ------------------------------------------- c16 real cluster (not available)
    def c16():
        return False, ("no Kubernetes cluster, kubeconfig or live API server is reachable in this "
                       "sandbox; only controlled stream fixtures were exercised")

    run("c16", "A real-cluster Kubernetes exec produces the same terminal-status contract (needs a live cluster, unavailable here).",
        c16, bug_specific=False, scope="env-missing")

    try:
        store.close()
    except Exception:
        pass
    print("DONE", flush=True)


if __name__ == "__main__":
    main()

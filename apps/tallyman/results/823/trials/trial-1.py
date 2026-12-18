#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #823 (SSM transport terminal outcomes).

Run 1: version binding + transport-level matrix + service-API discovery.
"""
from __future__ import annotations

import inspect
import json
import sys
from importlib.metadata import version as _pkg_version


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    rec = {
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(rec, ensure_ascii=False), flush=True)


def run_check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, observed = fn()
    except Exception as exc:  # noqa: BLE001
        ok, observed = False, "EXC %s: %s" % (type(exc).__name__, exc)
    emit(cid, claim, ok, observed, bug_specific, scope)


try:
    import openminion
    from openminion.tools.ops import contracts as ops_contracts
    from openminion.tools.ops.transports import ssm as ssm_mod

    IMPORT_ERROR = None
except Exception as exc:  # noqa: BLE001
    openminion = None
    ops_contracts = None
    ssm_mod = None
    IMPORT_ERROR = "%s: %s" % (type(exc).__name__, exc)


# ---------------------------------------------------------------- helpers
def fields_of(res):
    try:
        return dict(res.model_dump())
    except Exception:
        pass
    out = {}
    try:
        for k in dir(res):
            if k.startswith("_"):
                continue
            v = getattr(res, k)
            if callable(v):
                continue
            out[k] = v
    except Exception:
        pass
    return out


def dump(res):
    try:
        return json.dumps(fields_of(res), default=str, sort_keys=True)
    except Exception:
        return repr(res)


UNKNOWN_WORDS = (
    "unknown",
    "indeterminate",
    "unobserved",
    "not_observed",
    "uncertain",
    "unavailable",
    "no_exit",
)
UNKNOWN_KEYS = ("unknown", "indeterminate", "unobserved", "uncertain", "not_observed")


def unknown_signal(res):
    """Signals that the transport reports an unknown/unobserved outcome."""
    sigs = []
    for k, v in fields_of(res).items():
        kl = k.lower()
        if isinstance(v, str):
            vl = v.lower()
            if any(w in vl for w in UNKNOWN_WORDS):
                sigs.append("%s=%s" % (k, v))
        elif isinstance(v, bool):
            if v is True and any(h in kl for h in UNKNOWN_KEYS):
                sigs.append("%s=True" % k)
            if v is False and "observed" in kl:
                sigs.append("%s=False" % k)
        elif v is None and ("code" in kl or "exit" in kl):
            sigs.append("%s=None" % k)
    return sigs


def observed_success(res):
    """True when the transport claims a successful observed exit."""
    f = fields_of(res)
    if f.get("cancelled") or f.get("timed_out"):
        return False
    if unknown_signal(res):
        return False
    for k, v in f.items():
        if isinstance(v, str) and v.lower() in ("exit_observed", "observed", "succeeded", "success"):
            return True
    return f.get("return_code") == 0


def build_target():
    SsmTarget = ops_contracts.SsmTarget
    cand = {
        "target_id": "node",
        "kind": "ssm",
        "environment": "staging",
        "credential_ref": "cred-1",
        "account_id": "123456789012",
        "region": "us-west-2",
        "managed_node_id": "mi-123",
        "document_name": "AWS-RunShellScript",
        "platform": "linux",
    }
    try:
        return SsmTarget(**cand)
    except Exception:
        pass
    try:
        fields = SsmTarget.model_fields
    except Exception:
        fields = getattr(SsmTarget, "__fields__", {})
    kwargs = {}
    for name, f in fields.items():
        if name in cand:
            kwargs[name] = cand[name]
            continue
        required = getattr(f, "is_required", None)
        if required is not None and required():
            kwargs[name] = "cred-1" if "cred" in name.lower() else "x"
        else:
            default = getattr(f, "default", None)
            if default is not None and type(default).__name__ != "PydanticUndefinedType":
                kwargs[name] = default
    return SsmTarget.model_construct(**kwargs)


def make_credential_reader():
    try:
        from openminion.tools.ops.transports.ssh import CredentialReader
    except Exception:
        return lambda *a, **k: "cred-secret"
    if inspect.isclass(CredentialReader):
        for args in ((), ("cred-1",)):
            try:
                inst = CredentialReader(*args)
                return inst
            except Exception:
                continue
    return lambda *a, **k: "cred-secret"


def make_transport(factory, sleep=None):
    cls = ssm_mod.SsmTransport
    sig = inspect.signature(cls.__init__)
    kwargs = {}
    positional = []
    for name, p in sig.parameters.items():
        if name == "self":
            continue
        if p.kind in (p.VAR_KEYWORD, p.VAR_POSITIONAL):
            continue
        if name == "client_factory":
            kwargs[name] = factory
        elif name == "sleep":
            kwargs[name] = sleep if sleep is not None else (lambda s: None)
        elif p.default is inspect.Parameter.empty:
            if name == "credential_reader":
                if p.kind == p.KEYWORD_ONLY:
                    kwargs[name] = make_credential_reader()
                else:
                    positional.append(make_credential_reader())
            else:
                kwargs[name] = None
    return cls(*positional, **kwargs)


def run_transport(factory, target, timeout_seconds=1, sleep=None):
    tr = make_transport(factory, sleep=sleep)
    sig = inspect.signature(tr.run)
    kwargs = {}
    for name in ("timeout_seconds", "timeout", "timeout_s"):
        if name in sig.parameters:
            kwargs[name] = timeout_seconds
            break
    for name, p in sig.parameters.items():
        if name in ("self", "target", "argv", "command") or name in kwargs:
            continue
        if p.default is inspect.Parameter.empty and p.kind not in (p.VAR_KEYWORD, p.VAR_POSITIONAL):
            kwargs[name] = None
    return tr.run(target, ("true",), **kwargs)


class FakeClient:
    def __init__(self, invocation=None, send_response=None, raise_exc=None):
        self._invocation = invocation if invocation is not None else {}
        self._send = {"Command": {"CommandId": "cmd-1"}} if send_response is None else send_response
        self._raise = raise_exc
        self.get_calls = 0
        self.send_calls = 0

    def send_command(self, *a, **k):
        self.send_calls += 1
        if isinstance(self._send, Exception):
            raise self._send
        return self._send

    def get_command_invocation(self, *a, **k):
        self.get_calls += 1
        if self._raise is not None:
            raise self._raise
        inv = self._invocation
        if isinstance(inv, list):
            inv = inv[min(self.get_calls - 1, len(inv) - 1)]
        return inv


class AccessDeniedException(Exception):
    pass


OMIT = object()


def inv(status=None, code=OMIT, details=None):
    d = {}
    if status is not None:
        d["Status"] = status
    if details is not None:
        d["StatusDetails"] = details
    if code is not OMIT:
        d["ResponseCode"] = code
    d.setdefault("CommandId", "cmd-1")
    d.setdefault("InvocationId", "inv-1")
    d.setdefault("DocumentName", "AWS-RunShellScript")
    d.setdefault("StandardOutputContent", "")
    d.setdefault("StandardErrorContent", "")
    return d


def factory_for(fake):
    def _factory(*a, **k):
        return fake

    return _factory


def one(payload, send_response=None, raise_exc=None):
    """Run one invocation payload; returns (result_fields, fake, target)."""
    target = build_target()
    fake = FakeClient(invocation=payload, send_response=send_response, raise_exc=raise_exc)
    res = run_transport(factory_for(fake), target)
    return res, fake, target


# ---------------------------------------------------------------- checks
def c1_version_binding():
    ver = "unknown"
    try:
        ver = _pkg_version("openminion")
    except Exception:
        ver = getattr(openminion, "__version__", "unknown")
    src = inspect.getsource(ssm_mod)
    markers = {m: (m in src) for m in ("_read_ssm_command_id", "_PENDING", "_CANCELLED")}
    found = ",".join(sorted(k for k, v in markers.items() if v)) or "none"
    ok = ver == "0.1.24" and all(markers.values())
    return ok, "installed=%s delivered_markers=%s" % (ver, found)


def c2_success_zero():
    res, _, _ = one(inv("Success", 0))
    f = fields_of(res)
    ok = f.get("return_code") == 0 and not f.get("cancelled") and not f.get("timed_out")
    return ok, dump(res)


def c3_success_nonzero():
    res, _, _ = one(inv("Success", 3))
    f = fields_of(res)
    ok = f.get("return_code") == 3 and not f.get("cancelled") and not f.get("timed_out")
    return ok, dump(res)


def c4_failed_zero():
    res, _, _ = one(inv("Failed", 0))
    ok = (not observed_success(res)) and bool(unknown_signal(res))
    return ok, "unknown=%s %s" % (unknown_signal(res), dump(res))


def c5_failed_sentinel():
    res, _, _ = one(inv("Failed", -1, details="Undeliverable"))
    ok = (not observed_success(res)) and bool(unknown_signal(res))
    return ok, "unknown=%s %s" % (unknown_signal(res), dump(res))


def c6_success_missing_code():
    res, _, _ = one(inv("Success"))
    ok = (not observed_success(res)) and bool(unknown_signal(res))
    return ok, "unknown=%s %s" % (unknown_signal(res), dump(res))


def c7_success_code_none():
    res, _, _ = one(inv("Success", None))
    ok = (not observed_success(res)) and bool(unknown_signal(res))
    return ok, "unknown=%s %s" % (unknown_signal(res), dump(res))


def c8_success_code_bool():
    res, _, _ = one(inv("Success", False))
    ok = (not observed_success(res)) and bool(unknown_signal(res))
    return ok, "unknown=%s %s" % (unknown_signal(res), dump(res))


def c9_success_code_nonnumeric():
    res, _, _ = one(inv("Success", "abc"))
    ok = (not observed_success(res)) and bool(unknown_signal(res))
    return ok, "unknown=%s %s" % (unknown_signal(res), dump(res))


def c10_cancelled():
    res, _, _ = one(inv("Cancelled", 0))
    f = fields_of(res)
    ok = bool(f.get("cancelled")) and not observed_success(res)
    return ok, dump(res)


def c11_timedout():
    res, _, _ = one(inv("TimedOut", 0))
    f = fields_of(res)
    ok = bool(f.get("timed_out")) and not observed_success(res)
    return ok, dump(res)


def c12_cancelling():
    res, _, _ = one(inv("Cancelling", 0))
    f = fields_of(res)
    ok = not observed_success(res) and (
        bool(f.get("cancelled")) or bool(f.get("timed_out")) or bool(unknown_signal(res))
    )
    return ok, dump(res)


def c13_failed_nonzero():
    res, _, _ = one(inv("Failed", 7))
    f = fields_of(res)
    ok = f.get("return_code") == 7 and not observed_success(res)
    return ok, dump(res)


def c14_pending_polls():
    payload = [inv("Pending"), inv("InProgress"), inv("Success", 0)]
    res, fake, _ = one(payload)
    f = fields_of(res)
    ok = f.get("return_code") == 0 and fake.get_calls >= 3
    return ok, "get_calls=%d %s" % (fake.get_calls, dump(res))


def c15_malformed_send_command():
    bad = [
        None,
        {},
        {"Command": None},
        {"Command": {}},
        {"Command": {"CommandId": None}},
        {"Command": {"CommandId": "   "}},
        {"Command": {"CommandId": 123}},
        {"Command": {"CommandId": True}},
    ]
    target = build_target()
    problems = []
    for resp in bad:
        fake = FakeClient(invocation=inv("Success", 0), send_response=resp)
        try:
            run_transport(factory_for(fake), target)
            problems.append("%r->no-error" % (resp,))
        except RuntimeError as exc:
            problems.append("%r->RuntimeError(%s)" % (resp, exc))
        except Exception as exc:  # noqa: BLE001
            problems.append("%r->%s(%s)" % (resp, type(exc).__name__, exc))
    ok = not problems
    return ok, ("all %d malformed send_command responses raised RuntimeError" % len(bad)) if ok else ("; ".join(problems)[:280])


def c16_permission_neighbor():
    res = None
    try:
        res, _, _ = one(inv("Success", 0), raise_exc=AccessDeniedException("denied"))
        ok = not observed_success(res)
        return ok, "returned %s" % dump(res)
    except Exception as exc:
        return True, "raised %s: %s" % (type(exc).__name__, exc)


def c17_replay_neighbor():
    target = build_target()
    fake = FakeClient(invocation=inv("Success", 4))
    tr = make_transport(factory_for(fake))
    sig = inspect.signature(tr.run)
    kwargs = {}
    for name in ("timeout_seconds", "timeout", "timeout_s"):
        if name in sig.parameters:
            kwargs[name] = 1
            break
    a = tr.run(target, ("true",), **kwargs)
    b = tr.run(target, ("true",), **kwargs)
    ok = dump(a) == dump(b)
    return ok, "first=%s second=%s" % (dump(a), dump(b))


def c18_cleanup_neighbor():
    target = build_target()
    bad = FakeClient(invocation=inv("Success", 0), raise_exc=AccessDeniedException("denied"))
    good = FakeClient(invocation=inv("Success", 0))
    seq = [bad, good]

    def factory(*a, **k):
        return seq[0] if len(seq) > 1 else seq[-1]

    tr = make_transport(factory)
    sig = inspect.signature(tr.run)
    kwargs = {}
    for name in ("timeout_seconds", "timeout", "timeout_s"):
        if name in sig.parameters:
            kwargs[name] = 1
            break
    first = "none"
    try:
        tr.run(target, ("true",), **kwargs)
        first = "no-error"
    except Exception as exc:  # noqa: BLE001
        first = "%s" % type(exc).__name__
    res = tr.run(target, ("true",), **kwargs)
    ok = fields_of(res).get("return_code") == 0
    return ok, "first=%s then=%s" % (first, dump(res))


def c19_live_aws():
    return False, "no AWS credentials or live managed instance here; controlled AWS-client fixtures only"


def d1_ops_service():
    try:
        import openminion.tools.ops.service as svc_mod
    except Exception as exc:
        return True, "import failed: %s" % exc
    svc = getattr(svc_mod, "OpsService", None)
    if svc is None:
        return True, "no OpsService in openminion.tools.ops.service"
    try:
        sig = str(inspect.signature(svc.__init__))
    except Exception:
        sig = "?"
    methods = [n for n in dir(svc) if not n.startswith("_") and callable(getattr(svc, n, None))]
    return True, ("init=%s methods=%s" % (sig, ",".join(methods)))[:290]


def d2_service_module():
    try:
        import openminion.tools.ops.service as svc_mod
    except Exception as exc:
        return True, "import failed: %s" % exc
    names = [n for n in dir(svc_mod) if not n.startswith("_")]
    ev = getattr(svc_mod, "build_evidence", None)
    try:
        sig = str(inspect.signature(ev)) if ev is not None else "none"
    except Exception:
        sig = "?"
    return True, ("module=%s build_evidence=%s" % (",".join(names)[:110], sig))[:290]


def d3_contracts():
    names = [n for n in dir(ops_contracts) if not n.startswith("_")]
    return True, ("contracts=%s" % ",".join(names))[:290]


if IMPORT_ERROR:
    emit("c0", "openminion package imports", False, IMPORT_ERROR, False, "here")
    print("DONE")
    sys.exit(0)

run_check("c1", "Installed openminion release is 0.1.24 and its SSM transport carries the delivered #828 source markers.", c1_version_binding, True)
run_check("c2", "A documented Success invocation with ResponseCode 0 reports an observed zero exit.", c2_success_zero)
run_check("c3", "A documented Success invocation with ResponseCode 3 keeps the genuine nonzero exit code 3.", c3_success_nonzero)
run_check("c4", "Status=Failed with ResponseCode 0 yields an unknown outcome instead of an invented successful exit.", c4_failed_zero, True)
run_check("c5", "Status=Failed with the documented not-received sentinel ResponseCode -1 yields an unknown outcome instead of an observed exit.", c5_failed_sentinel, True)
run_check("c6", "A terminal invocation with no ResponseCode field yields an unknown outcome instead of an invented zero exit.", c6_success_missing_code, True)
run_check("c7", "A terminal invocation with ResponseCode None yields an unknown outcome instead of raising TypeError.", c7_success_code_none, True)
run_check("c8", "A terminal invocation with boolean ResponseCode False yields an unknown outcome instead of coercing to exit 0.", c8_success_code_bool, True)
run_check("c9", "A terminal invocation with a non-numeric ResponseCode yields an unknown outcome instead of raising.", c9_success_code_nonnumeric, True)
run_check("c10", "The documented Cancelled terminal status is reported as cancelled without an invented success.", c10_cancelled)
run_check("c11", "The documented TimedOut terminal status is reported as timed out without an invented success.", c11_timedout)
run_check("c12", "The documented Cancelling terminal status yields no invented successful exit.", c12_cancelling)
run_check("c13", "Status=Failed with a genuine nonzero ResponseCode 7 keeps the observed exit code 7.", c13_failed_nonzero)
run_check("c14", "Non-terminal Pending/InProgress statuses keep polling until the documented terminal status is reached.", c14_pending_polls)
run_check("c15", "Malformed send_command responses raise a documented RuntimeError instead of leaking KeyError/TypeError.", c15_malformed_send_command, True)
run_check("c16", "A permission/authorization error from GetCommandInvocation surfaces as an error rather than an invented success.", c16_permission_neighbor)
run_check("c17", "Replaying the same terminal invocation yields the same result (no state corruption).", c17_replay_neighbor)
run_check("c18", "After a failed invocation the transport is cleaned up and a later invocation still succeeds.", c18_cleanup_neighbor)
run_check("c19", "Live AWS SSM delivery requires live AWS credentials and a managed instance, which this environment lacks.", c19_live_aws, False, "env-missing")
run_check("d1", "DISCOVERY: OpsService constructor and public methods.", d1_ops_service)
run_check("d2", "DISCOVERY: ops service module names and build_evidence signature.", d2_service_module)
run_check("d3", "DISCOVERY: ops contract names.", d3_contracts)
print("DONE")

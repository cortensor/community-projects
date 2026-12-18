#!/usr/bin/env python3
"""Discovery run #2 for issue #823: pin down R_FIX semantics + OpsService API.

Observations are kept very short so the trial table is not truncated.
"""
from __future__ import annotations

import inspect
import json
import sys


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok),
        "observed": str(observed)[:300], "bug_specific": bool(bug_specific),
        "scope": scope,
    }, ensure_ascii=False), flush=True)


try:
    from openminion.tools.ops import contracts as ops_contracts
    from openminion.tools.ops.transports import ssm as ssm_mod
    import openminion.tools.ops as ops_pkg
    import openminion.tools.ops.service as svc_mod
    IMPORT_ERR = None
except Exception as exc:  # noqa: BLE001
    ops_contracts = ssm_mod = ops_pkg = svc_mod = None
    IMPORT_ERR = "%s: %s" % (type(exc).__name__, exc)


def fields_of(res):
    try:
        return dict(res.model_dump())
    except Exception:
        pass
    out = {}
    for k in dir(res):
        if k.startswith("_"):
            continue
        v = getattr(res, k, None)
        if callable(v):
            continue
        out[k] = v
    return out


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
    return d


def build_target():
    SsmTarget = ops_contracts.SsmTarget
    cand = {
        "target_id": "node", "kind": "ssm", "environment": "staging",
        "credential_ref": "cred-1", "account_id": "123456789012",
        "region": "us-west-2", "managed_node_id": "mi-123",
        "document_name": "AWS-RunShellScript", "platform": "linux",
    }
    try:
        return SsmTarget(**cand)
    except Exception:
        pass
    kwargs = {}
    for name, f in SsmTarget.model_fields.items():
        if name in cand:
            kwargs[name] = cand[name]
        elif f.is_required():
            kwargs[name] = "cred-1" if "cred" in name.lower() else "x"
        elif f.default is not None and type(f.default).__name__ != "PydanticUndefinedType":
            kwargs[name] = f.default
    return SsmTarget.model_construct(**kwargs)


class FakeClient:
    def __init__(self, invocation=None, send_response=None):
        self._invocation = invocation if invocation is not None else {}
        self._send = {"Command": {"CommandId": "cmd-1"}} if send_response is None else send_response
        self.get_calls = 0

    def send_command(self, *a, **k):
        if isinstance(self._send, Exception):
            raise self._send
        return self._send

    def get_command_invocation(self, *a, **k):
        self.get_calls += 1
        inv_ = self._invocation
        if isinstance(inv_, list):
            inv_ = inv_[min(self.get_calls - 1, len(inv_) - 1)]
        return inv_


def make_transport(factory):
    cls = ssm_mod.SsmTransport
    sig = inspect.signature(cls.__init__)
    kwargs, positional = {}, []
    for name, p in sig.parameters.items():
        if name == "self" or p.kind in (p.VAR_KEYWORD, p.VAR_POSITIONAL):
            continue
        if name == "client_factory":
            kwargs[name] = factory
        elif name == "sleep":
            kwargs[name] = lambda s: None
        elif p.default is inspect.Parameter.empty:
            if name == "credential_reader":
                if p.kind == p.KEYWORD_ONLY:
                    kwargs[name] = "cred"
                else:
                    positional.append("cred")
            else:
                kwargs[name] = None
    return cls(*positional, **kwargs)


def run_transport(factory, target):
    tr = make_transport(factory)
    sig = inspect.signature(tr.run)
    kwargs = {}
    for name in ("timeout_seconds", "timeout", "timeout_s"):
        if name in sig.parameters:
            kwargs[name] = 1
            break
    return tr.run(target, ("true",), **kwargs)


def behavior(payload):
    """Compact behaviour code for one invocation payload."""
    target = build_target()
    fake = FakeClient(invocation=payload)
    try:
        res = run_transport(lambda *a, **k: fake, target)
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        if "unknown" in msg:
            return "EXC-UNK"
        if isinstance(exc, RuntimeError):
            return "EXC-RTE"
        return "EXC-%s" % type(exc).__name__
    f = fields_of(res)
    return "rc=%s c=%d t=%d" % (
        f.get("return_code"), int(bool(f.get("cancelled"))), int(bool(f.get("timed_out"))))


def d2():
    return behavior(inv("Failed", 7))


def d3():
    target = build_target()
    parts = []
    for st in ("Cancelled", "TimedOut", "Cancelling"):
        parts.append("%s=%s" % (st[:4], behavior(inv(st, 0))))
    fake = FakeClient(invocation=[inv("Pending"), inv("InProgress"), inv("Success", 0)])
    try:
        res = run_transport(lambda *a, **k: fake, target)
        parts.append("Poll=rc%s@%d" % (fields_of(res).get("return_code"), fake.get_calls))
    except Exception as exc:  # noqa: BLE001
        parts.append("Poll=EXC")
    return True, " ".join(parts)


def d4():
    parts = []
    for label, payload in (
        ("Miss", inv("Success")),
        ("Nul", inv("Success", None)),
        ("Bool", inv("Success", False)),
        ("Str", inv("Success", "abc")),
        ("Neg", inv("Failed", -1)),
    ):
        parts.append("%s=%s" % (label, behavior(payload)))
    return True, " ".join(parts)


def d5():
    names = [n for n in dir(svc_mod) if not n.startswith("_")]
    pkg = [n for n in dir(ops_pkg) if not n.startswith("_")]
    return True, ("svc=%s | pkg=%s" % (",".join(names)[:6], ",".join(pkg)[:8]))[:150]


def d6():
    svc = getattr(svc_mod, "OpsService", None)
    if svc is None:
        return True, "no OpsService; svc_mod names=%s" % ",".join(
            [n for n in dir(svc_mod) if not n.startswith("_")])[:140]
    try:
        init = str(inspect.signature(svc.__init__))
    except Exception:
        init = "?"
    meths = [n for n in dir(svc) if not n.startswith("_") and callable(getattr(svc, n, None))]
    return True, ("init=%s | meths=%s" % (init[:60], ",".join(meths)[:70]))[:150]


if IMPORT_ERR:
    emit("d0", "imports", False, IMPORT_ERR, False, "here")
    print("DONE")
    sys.exit(0)

emit("d2", "DISCOVERY: Failed + ResponseCode 7 behaviour on this release.", True, d2())
emit("d3", "DISCOVERY: Cancelled/TimedOut/Cancelling/Pending behaviour codes.", True, d3())
emit("d4", "DISCOVERY: missing/None/bool/str/negative ResponseCode behaviour codes.", True, d4())
emit("d5", "DISCOVERY: ops service module and package export names.", True, d5())
emit("d6", "DISCOVERY: OpsService constructor signature and public methods.", True, d6())
print("DONE")

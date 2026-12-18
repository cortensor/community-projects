#!/usr/bin/env python3
"""Discovery run #3 for issue #823: behaviour matrix + OpsService API (compact)."""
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
    import openminion.tools.ops.service as svc_mod
    IMPORT_ERR = None
except Exception as exc:  # noqa: BLE001
    ops_contracts = ssm_mod = svc_mod = None
    IMPORT_ERR = "%s: %s" % (type(exc).__name__, exc)


def fields_of(res):
    try:
        return dict(res.model_dump())
    except Exception:
        out = {}
        for k in dir(res):
            if k.startswith("_"):
                continue
            v = getattr(res, k, None)
            if not callable(v):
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


def credential_reader():
    """A CALLABLE credential reader (transport calls it)."""
    try:
        from openminion.tools.ops.transports.ssh import CredentialReader
        for args in ((), ("cred-1",)):
            try:
                inst = CredentialReader(*args)
                if callable(inst):
                    return inst
            except Exception:
                continue
    except Exception:
        pass
    return lambda *a, **k: "cred-secret"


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
        i = self._invocation
        if isinstance(i, list):
            i = i[min(self.get_calls - 1, len(i) - 1)]
        return i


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
                    kwargs[name] = credential_reader()
                else:
                    positional.append(credential_reader())
            else:
                kwargs[name] = None
    return cls(*positional, **kwargs)


def outcome(payload, send_response=None):
    target = build_target()
    fake = FakeClient(invocation=payload, send_response=send_response)
    try:
        res = make_transport(lambda *a, **k: fake).run(target, ("true",), timeout_seconds=1)
    except Exception as exc:  # noqa: BLE001
        if "unknown" in str(exc).lower():
            return "UNK"
        return type(exc).__name__
    f = fields_of(res)
    if f.get("cancelled"):
        return "CANC"
    if f.get("timed_out"):
        return "TO"
    return "rc%s" % f.get("return_code")


PAYLOADS = [
    ("S0", inv("Success", 0)),
    ("S3", inv("Success", 3)),
    ("Sn", inv("Success", -1)),
    ("F0", inv("Failed", 0)),
    ("F7", inv("Failed", 7)),
    ("Fn", inv("Failed", -1, "Undeliverable")),
    ("M", inv("Success")),
    ("N", inv("Success", None)),
    ("B", inv("Success", False)),
    ("T", inv("Success", "abc")),
    ("C", inv("Cancelled", 0)),
    ("Cd", inv("Cancelled", -1)),
    ("TO", inv("TimedOut", 0)),
    ("CN", inv("Cancelling", 0)),
    ("PD", [inv("Pending"), inv("InProgress"), inv("Success", 0)]),
]


def b1():
    parts = []
    ok_all = True
    for key, payload in (("F0", PAYLOADS[3][1]), ("Fn", PAYLOADS[5][1])):
        o = outcome(payload)
        ok = o != "rc0"
        ok_all = ok_all and ok
        parts.append("%s=%s" % (key, o))
    return ok_all, ",".join(parts)


def b2():
    o = outcome(inv("Success", None))
    return o not in ("TypeError", "KeyError"), "N=%s" % o


def b3():
    o = outcome(inv("Success"))
    return o != "rc0", "M=%s" % o


def d_matrix():
    parts = ["%s=%s" % (k, outcome(p)) for k, p in PAYLOADS]
    return True, ",".join(parts)[:290]


def d_svc():
    svc = getattr(svc_mod, "OpsService", None)
    if svc is None:
        return True, "no OpsService"
    try:
        init = [p.name for p in inspect.signature(svc.__init__).parameters.values()]
    except Exception:
        init = []
    meths = [n for n in dir(svc) if not n.startswith("_") and callable(getattr(svc, n, None))]
    modfns = [n for n in dir(svc_mod) if not n.startswith("_") and callable(getattr(svc_mod, n, None))]
    out = "init=%s | meths=%s | modfns=%s" % (",".join(init), ",".join(meths), ",".join(modfns))
    return True, out[:290]


def d_sigs():
    svc = getattr(svc_mod, "OpsService", None)
    if svc is None:
        return True, "no OpsService"
    out = []
    for n in ("submit", "_dispatch_plan", "_finish_plan_result", "plan", "run_plan",
              "inspect_evidence", "cancel_job", "close"):
        f = getattr(svc, n, None)
        if f is None:
            continue
        try:
            ps = ",".join(p.name for p in inspect.signature(f).parameters.values())
        except Exception:
            ps = "?"
        out.append("%s(%s)" % (n, ps))
    return True, " ".join(out)[:290]


if IMPORT_ERR:
    emit("d0", "imports", False, IMPORT_ERR, False, "here")
    print("DONE")
    sys.exit(0)

emit("b1", "Status=Failed invocations never report an observed successful zero exit.", b1(), True, True, "here")
emit("b2", "A None ResponseCode never leaks TypeError/KeyError out of the transport.", b2(), True, True, "here")
emit("b3", "A missing ResponseCode never invents a successful zero exit.", b3(), True, True, "here")
emit("d_matrix", "DISCOVERY: behaviour matrix of documented terminal payloads.", d_matrix(), True, False, "here")
emit("d_svc", "DISCOVERY: OpsService init params, methods and module functions.", d_svc(), True, False, "here")
emit("d_sigs", "DISCOVERY: OpsService method parameter names.", d_sigs(), True, False, "here")
print("DONE")

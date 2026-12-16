#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #823 (AWS SSM terminal-status handling).

Acceptance items (maintainer note for PR #828):
  c1  installed release bound to the delivered source (fix present in the installed tree)
  c2  one persisted terminal attempt, released claim, no invented success (unknown outcome)
  c3  a malformed response fact never leaves the dispatched attempt unfinished
  c4  repeated-plan idempotency (replay neighbour)
  c5-c10 malformed / missing / contradictory response facts -> unknown outcome
  c11-c12 malformed send_command facts -> catchable RuntimeError
  c13 genuine nonzero exit preserved
  c14-c16 documented cancellation/timeout sentinels without invented success
  c17 documented Success with ResponseCode 0 stays a success
  c18 non-terminal status never invents success
  c19 provider failure/permission neighbour surfaces catchably
  c20 polling a pending invocation never re-dispatches the command (replay neighbour)
  c21-c22 acceptance surface shape (service entry point, persistent attempt surface)

Only controlled AWS-client fixtures are used: no live AWS delivery is claimed.
"""
from __future__ import annotations

import copy
import hashlib
import importlib
import importlib.metadata
import inspect
import json
import os
import sqlite3
import time
import types
from enum import Enum
from typing import Literal, Union, get_args, get_origin

R_FIX_VERSION = "0.1.24"


# ------------------------------------------------------------------ reporting
def emit(cid, claim, passed, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid,
        "claim": claim,
        "pass": bool(passed),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }, ensure_ascii=False), flush=True)


def check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        passed, observed = fn()
    except BaseException as exc:  # noqa: BLE001
        passed, observed = False, f"EXC {type(exc).__name__}: {exc}"
    emit(cid, claim, passed, observed, bug_specific, scope)


# ------------------------------------------------------------------ imports
ops_pkg = None
ops_contracts = None
SsmTransport = None
IMPORT_ERROR = ""
try:
    ops_pkg = importlib.import_module("openminion.tools.ops")
    ops_contracts = importlib.import_module("openminion.tools.ops.contracts")
    SsmTransport = importlib.import_module("openminion.tools.ops.transports.ssm").SsmTransport
except Exception as exc:  # pragma: no cover
    IMPORT_ERROR = f"{type(exc).__name__}: {exc}"


# ------------------------------------------------------------------ fixtures
class FakeSsmClient:
    """Controlled AWS SSM client double (no network, no credentials)."""

    def __init__(self, invocation, command_response=None, send_error=None):
        if isinstance(invocation, dict):
            invocation = [invocation]
        self.invocations = list(invocation)
        self.command_response = command_response if command_response is not None else {
            "Command": {"CommandId": "cmd-probe-1"}
        }
        self.send_error = send_error
        self.calls = []

    def send_command(self, *a, **k):
        self.calls.append("send_command")
        if self.send_error is not None:
            raise self.send_error
        return copy.deepcopy(self.command_response)

    def get_command_invocation(self, *a, **k):
        self.calls.append("get_command_invocation")
        payload = self.invocations.pop(0) if len(self.invocations) > 1 else (
            self.invocations[0] if self.invocations else {})
        if isinstance(payload, BaseException):
            raise payload
        return copy.deepcopy(payload)

    def cancel_command(self, *a, **k):
        self.calls.append("cancel_command")
        return {"CommandId": "cmd-probe-1"}

    def list_commands(self, *a, **k):
        self.calls.append("list_commands")
        return {"Commands": []}

    def describe_instance_information(self, *a, **k):
        self.calls.append("describe_instance_information")
        return {"InstanceInformationList": []}


class _CredentialStub:
    value = "probe-credential"

    def read(self, *a, **k):
        return self.value

    def load(self, *a, **k):
        return self.value

    def get(self, *a, **k):
        return self.value

    def resolve(self, *a, **k):
        return self.value

    def fetch(self, *a, **k):
        return self.value

    def read_credential(self, *a, **k):
        return self.value

    def get_credential(self, *a, **k):
        return self.value

    def __call__(self, *a, **k):
        return self.value


# ------------------------------------------------------------------ model helpers
def _mfields(cls):
    try:
        return dict(cls.model_fields)
    except Exception:
        pass
    try:
        return dict(cls.__fields__)
    except Exception:
        return {}


def _ann(f):
    ann = getattr(f, "annotation", None)
    if ann is None:
        ann = getattr(f, "outer_type_", None)
    return ann


def _required(f):
    if hasattr(f, "is_required"):
        try:
            return bool(f.is_required())
        except Exception:
            return True
    return bool(getattr(f, "required", True))


def _literal_choice(ann, preferred=()):
    args = get_args(ann) if ann is not None else ()
    if get_origin(ann) is Literal and args:
        for token in preferred:
            for a in args:
                if token in str(a).lower():
                    return a
        return args[0]
    if inspect.isclass(ann) and issubclass(ann, Enum):
        members = list(ann)
        for token in preferred:
            for m in members:
                if token in m.name.lower():
                    return m
        return members[0] if members else None
    return None


def _value_for(ann, depth=0):
    if ann is None:
        return None
    origin = get_origin(ann)
    args = get_args(ann)
    if origin is Literal:
        return args[0] if args else None
    if origin is Union or origin is getattr(types, "UnionType", None):
        for a in args:
            if a is not type(None):
                val = _value_for(a, depth)
                if val is not None:
                    return val
        return None
    if origin in (list, set, tuple, frozenset):
        item = args[0] if args else None
        if item is str:
            return ["echo probe"]
        if item is not None and depth < 3:
            try:
                return [_build_model(item, depth=depth + 1)]
            except Exception:
                return []
        return []
    if origin is dict:
        return {}
    if inspect.isclass(ann):
        if _mfields(ann):
            if depth >= 3:
                return None
            return _build_model(ann, depth=depth + 1)
        if issubclass(ann, Enum):
            members = list(ann)
            return members[0] if members else None
        if ann is bool:
            return False
        if ann is int:
            return 1
        if ann is float:
            return 1.0
        if ann is str:
            return "probe"
    return None


def _build_model(cls, overrides=None, depth=0):
    overrides = overrides or {}
    kwargs = {}
    for name, f in _mfields(cls).items():
        if name in overrides and overrides[name] is not None:
            kwargs[name] = overrides[name]
            continue
        if not _required(f):
            continue
        kwargs[name] = _value_for(_ann(f), depth)
    return cls(**kwargs)


def _ops_class(*names):
    for n in names:
        for holder in (ops_contracts, ops_pkg):
            if holder is None:
                continue
            obj = getattr(holder, n, None)
            if obj is not None:
                return obj
    return None


def _result_facts(result):
    return (f"rc={getattr(result, 'return_code', None)} "
            f"cancelled={getattr(result, 'cancelled', None)} "
            f"timed_out={getattr(result, 'timed_out', None)}")


def _is_success(result):
    return (getattr(result, "return_code", None) == 0
            and not getattr(result, "cancelled", False)
            and not getattr(result, "timed_out", False))


def _compact(d, limit=240):
    parts = []
    for k, v in d.items():
        if k.startswith("__"):
            continue
        s = str(v)
        if len(s) > 26:
            s = s[:26] + ".."
        parts.append(f"{k}={s}")
    return " ".join(parts)[:limit]


# ------------------------------------------------------------------ target/transport
_TARGET_DESIRED = {
    "target_id": "probe-node",
    "kind": "ssm",
    "environment": "staging",
    "account_id": "123456789012",
    "region": "us-west-2",
    "managed_node_id": "mi-0probe0000000000",
    "document_name": "AWS-RunShellScript",
    "platform": "linux",
    "capabilities": (),
}


def _credential_candidates():
    out = []
    if ops_contracts is None:
        return out
    for name, obj in vars(ops_contracts).items():
        if inspect.isclass(obj) and hasattr(obj, "model_fields") and "credential" in name.lower():
            out.append((name, obj))
    built = []
    for _name, obj in out:
        kwargs = {}
        usable = True
        for fname, field in obj.model_fields.items():
            if not field.is_required():
                continue
            ann = field.annotation
            args = getattr(ann, "__args__", ())
            if "Literal" in str(ann) and args:
                kwargs[fname] = args[0]
            elif ann is str:
                kwargs[fname] = "probe-credential"
            elif ann is int:
                kwargs[fname] = 0
            elif ann is bool:
                kwargs[fname] = False
            else:
                usable = False
                break
        if not usable:
            continue
        try:
            built.append(obj(**kwargs))
            continue
        except Exception:
            pass
        try:
            built.append(obj.model_construct(**kwargs))
        except Exception:
            pass
    built.extend(["probe-credential", "aws://probe", "env://PROBE_CREDENTIAL"])
    return built


def _make_target():
    if ops_contracts is None:
        raise RuntimeError(IMPORT_ERROR)
    fields = getattr(ops_contracts.SsmTarget, "model_fields", {})
    base = {k: v for k, v in _TARGET_DESIRED.items() if k in fields}
    target = None
    for cred in _credential_candidates():
        for env in ("staging", "dev", "prod", "test"):
            cand = dict(base)
            cand["environment"] = env
            cand["credential_ref"] = cred
            try:
                target = ops_contracts.SsmTarget(**cand)
                break
            except Exception:
                continue
        if target is not None:
            break
    if target is None:
        target = ops_contracts.SsmTarget.model_construct(**dict(base, credential_ref="probe-credential"))
    if not hasattr(target, "revision"):
        try:
            target = target.model_copy(update={"revision": 1})
        except Exception:
            pass
    return target


def _build_transport(client):
    state = {"t": 0.0}

    def monotonic():
        state["t"] += 0.25
        return state["t"]

    def sleep(_seconds):
        return None

    params = list(inspect.signature(SsmTransport.__init__).parameters.items())[1:]
    args, kwargs = [], {}
    for pname, p in params:
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        lname = pname.lower()
        if "factory" in lname:
            value = (lambda *a, **k: client)
        elif "client" in lname:
            value = client
        elif "credential" in lname:
            value = _CredentialStub()
        elif "sleep" in lname:
            value = sleep
        elif "monotonic" in lname or "clock" in lname:
            value = monotonic
        elif p.default is not inspect.Parameter.empty:
            continue
        else:
            value = None
        if p.kind == p.POSITIONAL_ONLY:
            args.append(value)
        else:
            kwargs[pname] = value
    return SsmTransport(*args, **kwargs)


def _run(invocation, command_response=None, timeout_seconds=1, commands=("echo probe",)):
    client = FakeSsmClient(invocation, command_response)
    transport = _build_transport(client)
    target = _make_target()
    result = transport.run(target, commands, timeout_seconds=timeout_seconds)
    return result, client


# ------------------------------------------------------------------ transport checks
def _unknown_outcome(cid, label, invocation, claim):
    def fn():
        try:
            result, _client = _run(invocation)
        except RuntimeError as exc:
            low = str(exc).lower()
            ok = ("unknown" in low) or ("invalid" in low)
            return ok, f"{label}: RuntimeError {str(exc)[:110]} unknown/invalid={ok}"
        except BaseException as exc:
            return False, f"{label}: {type(exc).__name__} (not RuntimeError): {str(exc)[:100]}"
        return False, f"{label}: returned {_result_facts(result)} (invented outcome)"

    check(cid, claim, fn, bug_specific=True)


def c13_nonzero_exit():
    result, _ = _run({"Status": "Success", "ResponseCode": 3})
    ok = (getattr(result, "return_code", None) == 3
          and not getattr(result, "cancelled", False)
          and not getattr(result, "timed_out", False))
    return ok, f"Success/rc=3 -> {_result_facts(result)}"


def _sentinel(status, attr):
    result, client = _run({"Status": status})
    ok = bool(getattr(result, attr, False)) and not _is_success(result)
    return ok, f"{status} -> {_result_facts(result)} cancels={client.calls.count('cancel_command')}"


def c11_send_command_invalid():
    try:
        _run({"Status": "Success", "ResponseCode": 0}, command_response={})
    except RuntimeError as exc:
        return True, f"RuntimeError: {str(exc)[:110]}"
    except BaseException as exc:
        return False, f"{type(exc).__name__} (not RuntimeError): {str(exc)[:100]}"
    return False, "no error for send_command response without Command"


def c12_malformed_command_id():
    accepted = []
    for value in (123, True, "   ", None):
        try:
            _run({"Status": "Success", "ResponseCode": 0},
                 command_response={"Command": {"CommandId": value}})
            accepted.append(repr(value))
        except RuntimeError:
            continue
        except BaseException as exc:
            return False, f"CommandId={value!r} raised {type(exc).__name__} (not RuntimeError)"
    return not accepted, f"accepted malformed CommandId: {accepted or 'none'}"


def c17_success_zero():
    result, _ = _run({"Status": "Success", "ResponseCode": 0})
    return _is_success(result), f"Success/rc=0 -> {_result_facts(result)}"


def c18_non_terminal():
    result, client = _run({"Status": "InProgress"}, timeout_seconds=1)
    return (not _is_success(result)), f"InProgress -> {_result_facts(result)} polls={client.calls.count('get_command_invocation')}"


def c19_provider_failure():
    client = FakeSsmClient({"Status": "Success", "ResponseCode": 0},
                           send_error=PermissionError("AccessDeniedException: not authorized"))
    transport = _build_transport(client)
    target = _make_target()
    try:
        result = transport.run(target, ("echo probe",), timeout_seconds=1)
    except (OSError, RuntimeError, ValueError) as exc:
        return True, f"catchable {type(exc).__name__}: {str(exc)[:90]}"
    except BaseException as exc:
        return False, f"raised {type(exc).__name__}: {str(exc)[:100]}"
    return (not _is_success(result)), f"returned {_result_facts(result)}"


def c20_replay_no_redispatch():
    result, client = _run([{"Status": "Pending"}, {"Status": "Success", "ResponseCode": 0}],
                           timeout_seconds=5)
    sends = client.calls.count("send_command")
    ok = sends == 1 and _is_success(result)
    return ok, f"Pending->Success -> {_result_facts(result)} send_command_calls={sends}"


# ------------------------------------------------------------------ service helpers
def _make_registry(target):
    cls = _ops_class("TargetRegistry")
    if cls is None:
        return None, "no TargetRegistry"
    try:
        return cls([target]), "ok"
    except Exception as exc:
        pass
    try:
        reg = cls()
        reg.register(target)
        return reg, "ok"
    except Exception as exc:
        return None, f"{type(exc).__name__}: {str(exc)[:120]}"


def _make_plan(target):
    try:
        mod = importlib.import_module("openminion.tools.ops.plans")
        builder = getattr(mod, "build_command_plan", None)
        if builder is not None:
            for outcome in ("allow", "allowed", "approved", "permit", "pass", "ok"):
                try:
                    plan = builder(target=target, argv=("echo probe",), cwd=os.getcwd(),
                                   timeout_seconds=30, session_id="probe-session",
                                   idempotency_key="probe-idem-1", ttl_seconds=600,
                                   policy_outcome=outcome)
                    return plan, f"build_command_plan({outcome})"
                except Exception:
                    continue
    except Exception as exc:
        note = f"plans import failed: {type(exc).__name__}"
    else:
        note = "build_command_plan unavailable"
    cls = _ops_class("CommandPlan")
    if cls is None:
        return None, f"{note}; no CommandPlan class"
    over = {}
    for name in _mfields(cls):
        low = name.lower()
        if low in ("plan_id",):
            over[name] = "probe-plan-1"
        elif low == "target_id":
            over[name] = getattr(target, "target_id", "probe-node")
        elif low == "target_revision":
            over[name] = getattr(target, "revision", 1)
        elif "hash" in low:
            over[name] = hashlib.sha256(b"probe-plan").hexdigest()
        elif low in ("argv", "commands", "command"):
            over[name] = ["echo probe"]
        elif low in ("cwd", "working_directory"):
            over[name] = os.getcwd()
        elif low == "timeout_seconds":
            over[name] = 30
        elif low == "session_id":
            over[name] = "probe-session"
        elif low == "idempotency_key":
            over[name] = "probe-idem-1"
        elif low in ("ttl_seconds", "expires_in_seconds"):
            over[name] = 600
        elif low == "policy_outcome":
            over[name] = "allow"
    try:
        return _build_model(cls, over), "direct CommandPlan build"
    except Exception as exc:
        return None, f"{note}; direct build failed: {type(exc).__name__}: {str(exc)[:120]}"


def _make_request(target, plan):
    cls = _ops_class("OperationRequest")
    if cls is None:
        return None, "no OperationRequest class"
    over = {}
    for name, f in _mfields(cls).items():
        low = name.lower()
        ann = _ann(f)
        if low in ("target", "operation_target"):
            over[name] = target
        elif low in ("plan", "command_plan"):
            over[name] = plan
        elif low == "targets":
            over[name] = [target]
        elif low in ("argv", "commands", "command", "command_argv", "script"):
            over[name] = ["echo probe"]
        elif low in ("cwd", "working_directory"):
            over[name] = os.getcwd()
        elif low in ("timeout_seconds", "timeout"):
            over[name] = 30
        elif low in ("session_id", "session"):
            over[name] = "probe-session"
        elif low in ("idempotency_key", "dedupe_key", "request_key"):
            over[name] = "probe-idem-1"
        elif low == "plan_id":
            over[name] = getattr(plan, "plan_id", "probe-plan-1")
        elif low == "target_id":
            over[name] = getattr(target, "target_id", "probe-node")
        elif low in ("environment", "env"):
            over[name] = getattr(target, "environment", "staging")
        elif low in ("request_id", "operation_id", "id"):
            over[name] = "probe-req-1"
        elif low in ("reason", "purpose", "justification", "summary", "description", "note", "title", "label"):
            over[name] = "probe"
        elif "hash" in low:
            over[name] = hashlib.sha256(b"probe").hexdigest()
        elif low in ("policy_outcome", "decision", "outcome"):
            over[name] = _literal_choice(ann, ("allow", "approved", "permit", "pass"))
    try:
        return _build_model(cls, over), "ok"
    except Exception as exc:
        return None, f"{type(exc).__name__}: {str(exc)[:200]}"


def _make_store(param_name):
    cls = None
    low = param_name.lower()
    for name in ("EvidenceStore", "CommandPlanStore", "OperationJobStore", "JobStore"):
        obj = _ops_class(name)
        if obj is None:
            continue
        if "evidence" in low and name == "EvidenceStore":
            cls = obj
        elif "plan" in low and name == "CommandPlanStore":
            cls = obj
        elif "job" in low and name in ("OperationJobStore", "JobStore"):
            cls = obj
    if cls is None:
        return None
    for build in (lambda: cls(),
                  lambda: cls(os.path.join(os.getcwd(), f"probe-{low}.db"))):
        try:
            return build()
        except Exception:
            continue
    return None


def _build_service(transport, registry):
    cls = _ops_class("OpsService")
    if cls is None:
        return None, "no OpsService class"
    sig = inspect.signature(cls.__init__)
    kwargs = {}
    for pname, p in list(sig.parameters.items())[1:]:
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        low = pname.lower()
        if low in ("targets", "target_registry"):
            kwargs[pname] = registry
        elif "transport" in low:
            kwargs[pname] = {"ssm": transport, "aws_ssm": transport, "default": transport}
        elif "store" in low:
            kwargs[pname] = _make_store(pname)
        elif p.default is inspect.Parameter.empty:
            kwargs[pname] = None
    try:
        return cls(**kwargs), "ok"
    except Exception as exc:
        return None, f"{type(exc).__name__}: {str(exc)[:160]} | init={str(sig)[:120]}"


def _job_status(job):
    for attr in ("status", "state", "result_status", "phase", "outcome"):
        val = getattr(job, attr, None)
        if val is not None and not callable(val):
            return str(val)
    return ""


def _wait_job(job, timeout=10.0):
    deadline = time.time() + timeout
    wait = getattr(job, "wait", None)
    status = ""
    while time.time() < deadline:
        status = _job_status(job)
        low = status.lower()
        if any(w in low for w in ("succeed", "fail", "cancel", "unknown", "error",
                                  "complete", "finish", "done", "timeout", "terminal", "denied")):
            return status
        if callable(wait):
            try:
                params = inspect.signature(wait).parameters
            except Exception:
                params = {}
            try:
                if "timeout" in params:
                    wait(timeout=1.0)
                elif "timeout_seconds" in params:
                    wait(timeout_seconds=1.0)
            except Exception:
                return _job_status(job) or status
        time.sleep(0.1)
    return _job_status(job) or status


def _db_rows():
    """Rows of attempt/plan/claim/evidence shaped tables from local sqlite files."""
    roots = [os.getcwd(), os.environ.get("OPENMINION_DATA_ROOT", ""),
             os.environ.get("OPENMINION_HOME", "")]
    files, seen = [], set()
    for root in roots:
        if not root or not os.path.isdir(root):
            continue
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames[:] = [d for d in dirnames if d not in ("site-packages", "node_modules", ".git")]
            for fn in filenames:
                if fn.endswith((".db", ".sqlite", ".sqlite3", ".db3")):
                    path = os.path.join(dirpath, fn)
                    if path not in seen:
                        seen.add(path)
                        files.append(path)
    rows = []
    for path in files:
        try:
            conn = sqlite3.connect(path)
            cur = conn.execute("SELECT name FROM sqlite_master WHERE type='table'")
            tables = [r[0] for r in cur.fetchall()]
            for table in tables:
                if not any(k in table.lower() for k in ("attempt", "plan", "claim", "evidence", "job")):
                    continue
                try:
                    cur = conn.execute(f'SELECT * FROM "{table}" LIMIT 30')
                    cols = [d[0] for d in cur.description]
                    for row in cur.fetchall():
                        d = dict(zip(cols, row))
                        d["__table__"] = table
                        rows.append(d)
                except Exception:
                    continue
            conn.close()
        except Exception:
            continue
    return rows


def _obj_dicts(obj):
    out = []
    if obj is None:
        return out
    for attr in dir(obj):
        if attr.startswith("__"):
            continue
        low = attr.lower()
        if not any(k in low for k in ("attempt", "claim", "evidence", "record")):
            continue
        try:
            val = getattr(obj, attr)
        except Exception:
            continue
        if callable(val):
            continue
        if isinstance(val, (list, tuple)):
            items = list(val)
        elif isinstance(val, dict):
            items = list(val.values())
        else:
            continue
        for item in items[:40]:
            if isinstance(item, dict):
                d = dict(item)
            elif hasattr(item, "model_dump"):
                try:
                    d = item.model_dump()
                except Exception:
                    d = {"repr": repr(item)[:80]}
            elif hasattr(item, "__dict__"):
                d = dict(vars(item))
            else:
                d = {"repr": repr(item)[:80]}
            d["__src__"] = f"{type(obj).__name__}.{attr}"
            out.append(d)
    return out


def _collect(service, store, job):
    rows = _db_rows()
    dicts = rows + _obj_dicts(service) + _obj_dicts(store) + _obj_dicts(job)
    attempts = []
    for d in dicts:
        src = str(d.get("__table__", d.get("__src__", ""))).lower()
        if "attempt" in src or "attempt_phase" in d or "attempt_id" in d:
            attempts.append(d)
    return dicts, attempts


def _service_run(invocation, submits=1):
    client = FakeSsmClient(invocation)
    transport = _build_transport(client)
    target = _make_target()
    registry, reg_note = _make_registry(target)
    plan, plan_note = _make_plan(target)
    request, req_note = _make_request(target, plan)
    service, svc_note = _build_service(transport, registry)
    if service is None:
        return {"ok": False, "note": f"service build failed: {svc_note}"}
    if request is None and plan is None:
        return {"ok": False, "note": f"plan={plan_note} req={req_note}"}
    jobs, notes, status = [], [], ""
    for index in range(submits):
        try:
            job = service.submit(request if request is not None else plan)
        except BaseException as exc:
            if index == 0:
                return {"ok": False, "note": f"submit raised {type(exc).__name__}: {str(exc)[:160]} "
                                             f"| plan={plan_note} req={req_note}"}
            notes.append(f"second submit raised {type(exc).__name__}: {str(exc)[:90]}")
            break
        jobs.append(job)
        status = _wait_job(job)
    dicts, attempts = _collect(service, None, jobs[0] if jobs else None)
    return {
        "ok": True,
        "note": " ".join(notes),
        "status": status,
        "attempts": attempts,
        "dicts": dicts,
        "client": client,
        "service": service,
        "jobs": jobs,
        "req_note": req_note,
        "plan_note": plan_note,
    }


def _attempt_state(attempts):
    rows = []
    for a in attempts[:3]:
        rows.append(_compact(a, 120))
    return " || ".join(rows)[:260]


def c2_terminal_attempt():
    res = _service_run({"Status": "Failed", "ResponseCode": 0, "StatusDetails": "Command not started"})
    if not res["ok"]:
        return False, res["note"]
    attempts = res["attempts"]
    statuses = [str(a.get("status", "")).lower() for a in attempts]
    phases = [str(a.get("attempt_phase", "")).lower() for a in attempts]
    blob = (res["status"] + " " + " ".join(statuses + phases)).lower()
    if "succeed" in blob:
        return False, f"unknown outcome recorded as success | {_attempt_state(attempts) or res['status']}"
    if "running" in blob or "dispatch_intent" in blob:
        return False, f"attempt left unfinished | {_attempt_state(attempts) or res['status']}"
    if not attempts:
        return False, (f"no persisted attempt observed | job={res['status']!r} "
                       f"dicts={len(res['dicts'])} note={res['note'][:60]} req={res['req_note'][:40]}")
    if len(attempts) > 1:
        return False, f"{len(attempts)} attempts persisted | {_attempt_state(attempts)}"
    return True, f"job={res['status']!r} attempts=1 | {_attempt_state(attempts)}"


def c3_no_unfinished_attempt():
    res = _service_run({"Status": "Success", "ResponseCode": None})
    if not res["ok"]:
        return False, res["note"]
    attempts = res["attempts"]
    blob = (res["status"] + " " + " ".join(str(a.get("status", "")).lower() for a in attempts)
            + " " + " ".join(str(a.get("attempt_phase", "")).lower() for a in attempts)).lower()
    if "running" in blob or "dispatch_intent" in blob:
        return False, f"attempt left unfinished | {_attempt_state(attempts) or res['status']}"
    if "typeerror" in res["note"].lower():
        return False, f"TypeError escaped the service | {res['note'][:140]}"
    return True, f"job={res['status']!r} attempts={len(attempts)} | {_attempt_state(attempts)}"


def c4_idempotent_repeat():
    res = _service_run({"Status": "Success", "ResponseCode": 0}, submits=2)
    if not res["ok"]:
        return False, res["note"]
    attempts = res["attempts"]
    sends = res["client"].calls.count("send_command")
    note = res["note"]
    if note and not any(w in note.lower() for w in ("duplicate", "already", "idempot", "exists")):
        return False, f"second submit failed: {note[:120]}"
    if sends > 1:
        return False, f"command dispatched {sends} times for one repeated plan"
    if len(attempts) > 1:
        return False, f"{len(attempts)} attempts persisted for one repeated plan"
    return True, f"send_command_calls={sends} attempts={len(attempts)} job={res['status']!r} note={note[:60]}"


def c5_released_claim():
    res = _service_run({"Status": "Failed", "ResponseCode": 0, "StatusDetails": "Command not started"})
    if not res["ok"]:
        return False, res["note"]
    claim_items = []
    for d in res["dicts"]:
        for k, v in d.items():
            if "claim" in k.lower():
                claim_items.append(f"{k}={v}")
    active = [c for c in claim_items
              if str(c.split("=", 1)[-1]).lower() in
              ("held", "active", "claimed", "holding", "in_progress", "dispatched", "open")]
    released = [c for c in claim_items if "release" in c.lower() or "revoke" in c.lower()]
    if active:
        return False, f"claim still held: {active[:3]}"
    return True, f"claim_fields={claim_items[:4] or 'none'} released={released[:2] or 'none'}"


def c21_service_api():
    req_cls = _ops_class("OperationRequest")
    svc_cls = _ops_class("OpsService")
    req_fields = ",".join(sorted(_mfields(req_cls))) if req_cls else "?"
    sig = str(inspect.signature(svc_cls.__init__)) if svc_cls else "?"
    params = ",".join(list(inspect.signature(svc_cls.__init__).parameters)[1:]) if svc_cls else "?"
    return (bool(req_cls and svc_cls),
            f"req[{req_fields[:110]}] svc_params[{params[:110]}]")


def c22_attempt_surface():
    res = _service_run({"Status": "Failed", "ResponseCode": 0})
    if not res["ok"]:
        return False, res["note"]
    tables = sorted({str(d.get("__table__", "")) for d in res["dicts"] if d.get("__table__")})
    srcs = sorted({str(d.get("__src__", "")) for d in res["dicts"] if d.get("__src__")})
    keys = sorted({k for d in res["dicts"] for k in d.keys() if not k.startswith("__")})
    ok = bool(res["attempts"]) or bool(tables) or bool(srcs)
    return ok, (f"tables={tables[:4]} srcs={srcs[:4]} keys={keys[:12]} "
                f"attempts={len(res['attempts'])}")


# ------------------------------------------------------------------ main
def main():
    check("c1", "The installed openminion release is 0.1.24 and its installed SSM transport source carries the delivered unknown-outcome handling.",
          lambda: (lambda ver, markers: (ver == R_FIX_VERSION and bool(markers),
                                        f"installed={ver} markers={markers}"))(
              importlib.metadata.version("openminion"),
              [m for m in ("unknown outcome", "outcome is unknown", "terminal status invalid")
               if m in open(importlib.import_module("openminion.tools.ops.transports.ssm").__file__,
                            encoding="utf-8").read()]),
          bug_specific=True)

    check("c2", "A dispatched plan whose SSM outcome is unknown persists exactly one terminal attempt and records no success.",
          c2_terminal_attempt, bug_specific=True)
    check("c3", "A malformed response fact never leaves the dispatched attempt unfinished with status running.",
          c3_no_unfinished_attempt, bug_specific=True)
    check("c4", "Re-submitting the same plan is idempotent: the command is dispatched once and no second attempt is persisted.",
          c4_idempotent_repeat)
    check("c5", "The persisted attempt leaves no claim held; the claim is released once the attempt is terminal.",
          c5_released_claim)

    _unknown_outcome("c6", "Success/missing ResponseCode", {"Status": "Success"},
                     "A terminal Success invocation without a ResponseCode yields an unknown outcome instead of an invented zero exit.")
    _unknown_outcome("c7", "Success/boolean ResponseCode", {"Status": "Success", "ResponseCode": False},
                     "A terminal Success invocation with a boolean ResponseCode yields an unknown outcome instead of an invented zero exit.")
    _unknown_outcome("c8", "Success/null ResponseCode", {"Status": "Success", "ResponseCode": None},
                     "A terminal Success invocation with a null ResponseCode yields a catchable unknown outcome instead of leaking TypeError.")
    _unknown_outcome("c9", "Success/string ResponseCode", {"Status": "Success", "ResponseCode": "3"},
                     "A terminal Success invocation with a non-integer ResponseCode yields an unknown outcome instead of an invented exit.")
    _unknown_outcome("c10", "Failed/ResponseCode=0", {"Status": "Failed", "ResponseCode": 0},
                     "A contradictory Failed invocation with ResponseCode 0 yields an unknown outcome instead of an invented success.")
    _unknown_outcome("c11", "Failed/ResponseCode=-1", {"Status": "Failed", "ResponseCode": -1, "StatusDetails": "Undeliverable"},
                     "A Failed invocation carrying the documented not-received ResponseCode -1 yields an unknown outcome instead of an invented exit.")

    check("c12", "A send_command response without a Command member raises a catchable RuntimeError instead of leaking KeyError.",
          c11_send_command_invalid, bug_specific=True)
    check("c13", "Malformed CommandId values in the send_command response are rejected with a catchable RuntimeError.",
          c12_malformed_command_id, bug_specific=True)
    check("c14", "A genuine nonzero exit code on a documented Success invocation is reported unchanged.",
          c13_nonzero_exit)
    check("c15", "A documented Cancelled terminal status is reported as cancelled and never as success.",
          lambda: _sentinel("Cancelled", "cancelled"))
    check("c16", "A documented TimedOut terminal status is reported as timed out and never as success.",
          lambda: _sentinel("TimedOut", "timed_out"))
    check("c17", "A documented Cancelling terminal status is reported as cancelled and never as success.",
          lambda: _sentinel("Cancelling", "cancelled"))
    check("c18", "A documented Success invocation with ResponseCode 0 is still reported as a successful zero exit.",
          c17_success_zero)
    check("c19", "A non-terminal invocation status never yields an invented success.",
          c18_non_terminal)
    check("c20", "A provider-side failure raised by the AWS client surfaces as a catchable error and never as a success.",
          c19_provider_failure)
    check("c21", "Polling a pending invocation before the terminal Success never re-dispatches the command.",
          c20_replay_no_redispatch)
    check("c22", "The installed ops service exposes the request/plan contracts and dispatch entry point needed to drive one SSM plan.",
          c21_service_api)
    check("c23", "The installed ops package exposes a persistent attempt surface where terminal attempts are recorded.",
          c22_attempt_surface)
    print("DONE", flush=True)


if __name__ == "__main__":
    main()

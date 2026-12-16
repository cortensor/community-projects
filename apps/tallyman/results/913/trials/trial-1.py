#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #913.

runtime: persist audit events and record kill-switch interventions.
R_PREV=0.1.24 (no fix)  R_FIX=0.1.25 (fix published)
"""
from __future__ import annotations

import asyncio
import importlib
import inspect
import json
import os
import sys
import tempfile
import traceback
from datetime import datetime, timezone

TMP = tempfile.mkdtemp(prefix="probe913-")


def emit(cid, claim, passed, observed, bug_specific=False, scope="here"):
    obs = " ".join(str(observed).split())
    if len(obs) > 300:
        obs = obs[:297] + "..."
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(passed),
                                 "observed": obs, "bug_specific": bool(bug_specific),
                                 "scope": scope}, ensure_ascii=False), flush=True)


def run(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        r = fn()
        passed, observed = r if isinstance(r, tuple) else (bool(r), "ok")
        emit(cid, claim, passed, observed, bug_specific, scope)
    except Exception as exc:
        sys.stderr.write(traceback.format_exc() + "\n")
        emit(cid, claim, False, "%s: %s" % (type(exc).__name__, exc), bug_specific, scope)


def imp(name):
    return importlib.import_module(name)


def file_src(rel):
    import openminion
    p = os.path.join(os.path.dirname(os.path.abspath(openminion.__file__)), rel)
    with open(p, "r", encoding="utf-8", errors="replace") as fh:
        return fh.read()


def around(text, needle, before=120, after=1500):
    i = text.find(needle)
    if i < 0:
        return "<<not found: %s>>" % needle
    return text[max(0, i - before):i + after]


def dump(label, text):
    sys.stderr.write("\n===== %s =====\n%s\n" % (label, text))


def mk_event(ra, **over):
    kw = dict(kind="intervention_issued", actor_ref="runtime.manager", target_ref="trace:t1",
              timestamp=datetime.now(timezone.utc), trace_id="t1", session_id="s1",
              policy_ref="kill_switch", artifact_refs=(), redaction_mode="none",
              immutable=True, aggregate=False)
    kw.update(over)
    return ra.AuditEvent(**kw)


# ---------------------------------------------------------------- behaviour
def c1_durable_adapter_present():
    ca = imp("openminion.modules.controlplane.runtime.audit")
    cls = getattr(ca, "ControlPlaneAuditLog", None)
    if cls is None:
        raise AssertionError("ControlPlaneAuditLog is absent from the installed release")
    missing = [m for m in ("append", "delete", "iter_records") if not hasattr(cls, m)]
    if missing:
        raise AssertionError("adapter missing AuditLog methods %s" % missing)
    return True, "ControlPlaneAuditLog exposes append/delete/iter_records"


def c4_adapter_uses_controlplane_store():
    """Adapter must write through the existing controlplane put_audit/list_audit API."""
    ca = imp("openminion.modules.controlplane.runtime.audit")
    cls = getattr(ca, "ControlPlaneAuditLog", None)
    if cls is None:
        raise AssertionError("ControlPlaneAuditLog absent")
    ra = imp("openminion.modules.runtime.audit")
    calls = []

    class SpyStore:
        def put_audit(self, event):
            calls.append(("put_audit", dict(event)))
            return None

        def list_audit(self, *a, **k):
            calls.append(("list_audit", a, k))
            rows = [c for c in calls if c[0] == "put_audit"]
            return [c[1] for c in rows]

    adapter = cls(lambda: SpyStore())
    ev = mk_event(ra)
    adapter.append(ev)
    recs = list(adapter.iter_records())
    kinds = {c[0] for c in calls}
    if "put_audit" not in kinds:
        raise AssertionError("adapter did not call store.put_audit (calls=%s)" % kinds)
    if "list_audit" not in kinds:
        raise AssertionError("adapter did not call store.list_audit (calls=%s)" % kinds)
    return True, "append->put_audit, iter_records->list_audit; rows=%d" % len(recs)


def c2_best_effort_swallows_sink_error():
    ra = imp("openminion.modules.runtime.audit")
    fn = getattr(ra, "record_audit_events_best_effort", None)
    if fn is None:
        raise AssertionError("record_audit_events_best_effort is absent from the installed release")
    sig = inspect.signature(fn)
    dump("record_audit_events_best_effort", inspect.getsource(fn))

    class Boom:
        def append(self, event):
            raise RuntimeError("sink down")

        def iter_records(self):
            return []

        def delete(self, *a, **k):
            return 0

    ev = mk_event(ra)
    cands = {"events": [ev], "event": ev, "audit_log": Boom(), "log": Boom(),
             "actor_ref": "probe", "actor": "probe", "source": "probe"}
    kwargs = {}
    for name, p in sig.parameters.items():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if name in cands:
            kwargs[name] = cands[name]
        elif p.default is p.empty:
            raise AssertionError("unexpected required parameter %r in %s" % (name, sig))
    fn(**kwargs)  # must not raise for an ordinary sink failure
    return True, "sink RuntimeError swallowed by record_audit_events_best_effort"


def c2b_cancellation_propagates():
    """asyncio.CancelledError must propagate (never swallowed) through the best-effort path."""
    ra = imp("openminion.modules.runtime.audit")
    fn = getattr(ra, "record_audit_events_best_effort", None)
    if fn is None:
        raise AssertionError("record_audit_events_best_effort is absent from the installed release")
    sig = inspect.signature(fn)

    class Cancelled:
        def append(self, event):
            raise asyncio.CancelledError()

        def iter_records(self):
            return []

        def delete(self, *a, **k):
            return 0

    ev = mk_event(ra)
    cands = {"events": [ev], "event": ev, "audit_log": Cancelled(), "log": Cancelled(),
             "actor_ref": "probe", "actor": "probe", "source": "probe"}
    kwargs = {}
    for name, p in sig.parameters.items():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if name in cands:
            kwargs[name] = cands[name]
        elif p.default is p.empty:
            raise AssertionError("unexpected required parameter %r" % name)
    try:
        fn(**kwargs)
    except asyncio.CancelledError:
        return True, "CancelledError propagated out of the best-effort audit path"
    except Exception as exc:
        raise AssertionError("expected CancelledError, got %s: %s" % (type(exc).__name__, exc))
    raise AssertionError("CancelledError was swallowed by the best-effort audit path")


def find_store_classes():
    out = []
    for modname in ("openminion.modules.controlplane.runtime.store",
                    "openminion.modules.controlplane.storage.store",
                    "openminion.modules.controlplane"):
        try:
            m = imp(modname)
        except Exception:
            continue
        for name, obj in vars(m).items():
            if inspect.isclass(obj) and hasattr(obj, "put_audit") and hasattr(obj, "list_audit"):
                out.append((modname, name, obj))
    return out


def make_store():
    errors = []
    for modname, name, cls in find_store_classes():
        try:
            sig = inspect.signature(cls.__init__)
        except Exception:
            continue
        params = [p for n, p in sig.parameters.items() if n != "self"]
        required = [p for p in params if p.default is p.empty]
        attempts = []
        if not required:
            attempts.append({})
        else:
            kw = {}
            for p in required:
                n = p.name.lower()
                ann = str(p.annotation)
                if any(k in n for k in ("path", "file", "db", "dsn", "url", "sqlite", "dir")):
                    kw[p.name] = os.path.join(TMP, name + ".sqlite3")
                elif "bool" in ann:
                    kw[p.name] = False
                elif "int" in ann:
                    kw[p.name] = 0
                elif "str" in ann:
                    kw[p.name] = ""
                else:
                    kw[p.name] = None
            attempts.append(kw)
            attempts.append({})
        for kwargs in attempts:
            try:
                store = cls(**kwargs)
            except TypeError as exc:
                errors.append("%s: %s" % (name, exc))
                continue
            except Exception as exc:
                errors.append("%s: %s: %s" % (name, type(exc).__name__, exc))
                continue
            for meth in ("initialize", "ensure_schema", "open", "connect", "setup"):
                f = getattr(store, meth, None)
                if callable(f):
                    try:
                        f()
                    except Exception:
                        pass
            return store
    raise RuntimeError("no usable controlplane store: %s" % " | ".join(errors)[:200])


def c3_roundtrip_restart():
    ra = imp("openminion.modules.runtime.audit")
    ca = imp("openminion.modules.controlplane.runtime.audit")
    cls = getattr(ca, "ControlPlaneAuditLog", None)
    if cls is None:
        raise AssertionError("ControlPlaneAuditLog absent")
    store = make_store()
    adapter = cls(lambda: store)
    ev = mk_event(ra, target_ref="trace:t1", artifact_refs=("a1",), aggregate=False)
    rid = adapter.append(ev)
    # "restart": a brand new adapter (and new store handle) over the same durable store
    store2 = make_store()
    adapter2 = cls(lambda: store2)
    recs = list(adapter2.iter_records())
    flat = []
    for r in recs:
        flat.append(r[1] if isinstance(r, tuple) and len(r) == 2 else r)
    match = [e for e in flat if getattr(e, "trace_id", None) == "t1"]
    if not match:
        raise AssertionError("no record read back after restart (records=%d)" % len(flat))
    got = match[0]
    fields = ("kind", "actor_ref", "target_ref", "trace_id", "session_id", "policy_ref",
              "redaction_mode", "immutable", "aggregate")
    bad = [f for f in fields if getattr(got, f, "<missing>") != getattr(ev, f)]
    if bad:
        raise AssertionError("field mismatch after restart: %s" % bad)
    if tuple(getattr(got, "artifact_refs", ())) != ("a1",):
        raise AssertionError("artifact_refs mismatch: %r" % (getattr(got, "artifact_refs", None),))
    return True, "event_id=%s read back after restart with all 10 fields preserved" % rid


# ---------------------------------------------------------------- recon
def r1_manager():
    m = imp("openminion.services.runtime.manager")
    cls = m.AgentRuntimeManager
    init = str(inspect.signature(cls.__init__))
    meths = sorted(n for n in dir(cls) if not n.startswith("_"))
    dump("manager class", inspect.getsource(cls)[:9000])
    return True, "init%s methods=%s" % (init, ",".join(meths))


def r2_manager_kill_source():
    src = file_src("services/runtime/manager.py")
    dump("manager kill region", around(src, "def kill_switch", 3000, 5000))
    dump("manager audit region", around(src, "policy_ref=\"kill_switch\"", 2500, 1500))
    return True, around(src, "def kill_switch", 0, 280)


def r3_safety():
    m = imp("openminion.modules.brain.runtime.safety")
    cls = m.SafetyService
    init = str(inspect.signature(cls.__init__))
    meths = sorted(n for n in dir(cls) if not n.startswith("_"))
    dump("SafetyService source", inspect.getsource(cls)[:7000])
    return True, "init%s methods=%s" % (init, ",".join(meths))


def r4_api_surface():
    api = imp("openminion.api")
    names = sorted(n for n in dir(api) if not n.startswith("_"))
    dump("openminion.api dir", str(names))
    rt = getattr(api, "APIRuntime", None)
    if rt is None:
        return True, "openminion.api names=%s (no APIRuntime)" % ",".join(names)
    init = str(inspect.signature(rt.__init__))
    meths = sorted(n for n in dir(rt) if not n.startswith("_"))
    dump("APIRuntime source", inspect.getsource(rt)[:8000])
    return True, "APIRuntime init%s methods=%s" % (init, ",".join(meths))


def r5_infrastructure():
    src = file_src("api/core/infrastructure.py")
    dump("infrastructure durable audit wiring", around(src, "build_controlplane_audit_log", 1500, 1200))
    return True, around(src, "build_controlplane_audit_log", 0, 280)


def r6_store_classes():
    classes = find_store_classes()
    dump("store classes", "\n".join("%s.%s %s" % (m, n, inspect.signature(c.__init__))
                                    for m, n, c in classes))
    return True, "; ".join("%s.%s%s" % (m.split(".")[-1], n,
                                       inspect.signature(c.__init__)) for m, n, c in classes)


def r7_adapter_source():
    ca = imp("openminion.modules.controlplane.runtime.audit")
    cls = getattr(ca, "ControlPlaneAuditLog", None)
    if cls is None:
        raise AssertionError("ControlPlaneAuditLog absent")
    dump("adapter source", inspect.getsource(cls))
    return True, "methods=%s" % ",".join(sorted(n for n in dir(cls) if not n.startswith("_")))


def r8_intervention():
    src = file_src("modules/runtime/intervention.py")
    dump("intervention region", around(src, "kill_switch", 2500, 2500))
    return True, around(src, "audit_log", 0, 280)


def r9_runtime_audit_helpers():
    ra = imp("openminion.modules.runtime.audit")
    out = []
    for n in sorted(dir(ra)):
        o = getattr(ra, n)
        if callable(o) and not n.startswith("_"):
            try:
                out.append("%s%s" % (n, inspect.signature(o)))
            except Exception:
                out.append(n)
    dump("runtime audit helpers", "\n".join(out))
    return True, ",".join(out)[:280]


# ---------------------------------------------------------------- run
run("c1", "The published package exposes a durable AuditLog adapter over the existing controlplane audit store.",
    c1_durable_adapter_present, bug_specific=True)
run("c2", "Runtime audit events can be persisted best-effort through the wired log without letting an ordinary sink failure escape.",
    c2_best_effort_swallows_sink_error, bug_specific=True)
run("c3", "A durable audit event written through the adapter is read back after a restart with all fields preserved.",
    c3_roundtrip_restart)
run("c4", "The durable adapter writes through the existing controlplane store API (put_audit/list_audit) instead of a new store or table.",
    c4_adapter_uses_controlplane_store)
run("c5", "Cancellation is propagated (not swallowed) through the best-effort audit persistence path.",
    c2b_cancellation_propagates, bug_specific=True)
run("r1", "recon: runtime manager surface", r1_manager)
run("r2", "recon: manager kill_switch source", r2_manager_kill_source)
run("r3", "recon: SafetyService surface", r3_safety)
run("r4", "recon: api runtime surface", r4_api_surface)
run("r5", "recon: durable audit wiring", r5_infrastructure)
run("r6", "recon: controlplane store classes", r6_store_classes)
run("r7", "recon: durable adapter source", r7_adapter_source)
run("r8", "recon: runtime intervention module", r8_intervention)
run("r9", "recon: runtime audit helper signatures", r9_runtime_audit_helpers)
print("DONE")

#!/usr/bin/env python3
"""Recon + baseline checks for openminion issue #913 probe."""
from __future__ import annotations

import asyncio
import importlib
import inspect
import json
import os
import sys
import traceback
from datetime import datetime, timezone

TMP = os.path.join(os.environ.get("OPENMINION_DATA_ROOT", os.getcwd()), "probe913")
os.makedirs(TMP, exist_ok=True)


def emit(cid, claim, passed, observed, bug_specific=False, scope="here"):
    obs = " ".join(str(observed).split())
    if len(obs) > 300:
        obs = obs[:297] + "..."
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(passed),
                                 "observed": obs, "bug_specific": bool(bug_specific),
                                 "scope": scope}), flush=True)


def run(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        r = fn()
        passed, observed = r if isinstance(r, tuple) else (bool(r), "ok")
        emit(cid, claim, passed, observed, bug_specific, scope)
    except Exception as exc:
        sys.stderr.write(traceback.format_exc() + "\n")
        emit(cid, claim, False, "%s: %s" % (type(exc).__name__, exc), bug_specific, scope)


def imp(n):
    return importlib.import_module(n)


def mk_event(ra, **over):
    kw = dict(kind="intervention_issued", actor_ref="runtime.manager", target_ref="trace:t1",
              timestamp=datetime.now(timezone.utc), trace_id="t1", session_id="s1",
              policy_ref="kill_switch", artifact_refs=(), redaction_mode="none",
              immutable=True, aggregate=False)
    kw.update(over)
    return ra.AuditEvent(**kw)


ALIASES = {
    "actor_ref": ("actor_ref", "actor", "agent_id", "agent_ref", "principal"),
    "target_ref": ("target_ref", "target", "target_id", "subject_ref"),
    "policy_ref": ("policy_ref", "policy", "policy_id", "policy_name"),
    "trace_id": ("trace_id", "trace"),
    "session_id": ("session_id", "session"),
    "kind": ("kind", "event_type", "type"),
    "timestamp": ("timestamp", "ts", "created_at", "occurred_at"),
    "artifact_refs": ("artifact_refs", "artifacts"),
    "redaction_mode": ("redaction_mode", "redaction"),
    "immutable": ("immutable", "is_immutable"),
    "aggregate": ("aggregate", "is_aggregate"),
}


def canon(rec):
    out = {}
    for canonical, names in ALIASES.items():
        for n in names:
            if n in rec:
                out[canonical] = rec[n]
                break
    return out


class FakeStore:
    def __init__(self, rows=None):
        self.rows = list(rows or [])
        self.put_calls = 0
        self.list_calls = 0

    def put_audit(self, event):
        self.put_calls += 1
        rec = dict(event) if isinstance(event, dict) else {"event": repr(event)}
        row = dict(rec)
        row.setdefault("event_id", "ev-%d" % self.put_calls)
        row["details_json"] = json.dumps({**rec, **canon(rec)}, default=str, sort_keys=True)
        self.rows.append(row)

    def list_audit(self, *a, **k):
        self.list_calls += 1
        return list(self.rows)


# ------------------------------------------------------------------ recon
def rA():
    m = imp("openminion.services.runtime.manager")
    cls = m.AgentRuntimeManager
    ip = [n for n in inspect.signature(cls.__init__).parameters if n != "self"]
    kp = [n for n in inspect.signature(cls.kill_switch).parameters if n != "self"]
    keys = ("turn", "agent", "kill", "trace", "health", "close", "shutdown", "audit", "session")
    meth = [n for n in dir(cls) if not n.startswith("_") and any(k in n.lower() for k in keys)]
    return True, "init=%s kill=%s meth=%s" % (",".join(ip), ",".join(kp), ",".join(meth))


def rB():
    m = imp("openminion.modules.brain.runtime.safety")
    cls = m.SafetyService
    ip = [n for n in inspect.signature(cls.__init__).parameters if n != "self"]
    ks = str(inspect.signature(cls.kill))
    em = [n for n in dir(m) if n.startswith("emit") or "telemetry" in n.lower()]
    return True, "init=%s kill=%s emit=%s" % (",".join(ip), ks, ",".join(em))


def rC():
    ra = imp("openminion.modules.runtime.audit")
    out = []
    for n in sorted(dir(ra)):
        if "audit" not in n.lower() and "intervention" not in n.lower():
            continue
        o = getattr(ra, n)
        if callable(o):
            try:
                out.append("%s%s" % (n, inspect.signature(o)))
            except Exception:
                out.append(n)
    return True, " | ".join(out)


def rD():
    cp = imp("openminion.modules.controlplane")
    fn = getattr(cp, "build_controlplane_audit_log", None)
    bsig = str(inspect.signature(fn)) if fn is not None else "NONE"
    stores = []
    for modname in ("openminion.modules.controlplane.runtime.store",
                    "openminion.modules.controlplane.storage.store",
                    "openminion.modules.controlplane.storage"):
        try:
            m = imp(modname)
        except Exception:
            continue
        for name, obj in vars(m).items():
            if inspect.isclass(obj) and hasattr(obj, "put_audit") and hasattr(obj, "list_audit"):
                try:
                    ps = [n for n in inspect.signature(obj.__init__).parameters if n != "self"]
                except Exception:
                    ps = []
                stores.append("%s(%s)" % (name, ",".join(ps)))
    try:
        txt = open(os.path.join(os.path.dirname(imp("openminion").__file__),
                                "modules/controlplane/runtime/store.py"),
                   encoding="utf-8", errors="replace").read().lower()
    except Exception:
        txt = ""
    backend = "pg" if "postgres" in txt else ("sqlite" if "sqlite" in txt else "?")
    return True, "builder=%s stores=%s backend=%s" % (bsig, ";".join(stores)[:120], backend)


# ----------------------------------------------------------- behavioural
def c1():
    ca = imp("openminion.modules.controlplane.runtime.audit")
    cls = getattr(ca, "ControlPlaneAuditLog", None)
    if cls is None:
        raise AssertionError("no durable adapter class")
    miss = [m for m in ("append", "delete", "iter_records") if not hasattr(cls, m)]
    if miss:
        raise AssertionError("missing %s" % miss)
    return True, "adapter=%s methods ok" % cls.__name__


def c2():
    ra = imp("openminion.modules.runtime.audit")
    fn = getattr(ra, "record_audit_events_best_effort", None)
    if fn is None:
        raise AssertionError("no best-effort helper")
    sig = inspect.signature(fn)

    class Boom:
        def append(self, e):
            raise RuntimeError("sink down")

        def iter_records(self):
            return []

        def delete(self, *a, **k):
            return 0

    cands = {"events": [mk_event(ra)], "event": mk_event(ra), "audit_log": Boom(),
             "log": Boom(), "actor_ref": "probe", "actor": "probe", "source": "probe"}
    kw = {}
    for n, p in sig.parameters.items():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if n in cands:
            kw[n] = cands[n]
        elif p.default is p.empty:
            raise AssertionError("unknown required param %s" % n)
    fn(**kw)
    return True, "sink error swallowed"


def c3():
    ra = imp("openminion.modules.runtime.audit")
    fn = getattr(ra, "record_audit_events_best_effort", None)
    if fn is None:
        raise AssertionError("no best-effort helper")
    sig = inspect.signature(fn)

    class Canc:
        def append(self, e):
            raise asyncio.CancelledError()

        def iter_records(self):
            return []

        def delete(self, *a, **k):
            return 0

    cands = {"events": [mk_event(ra)], "event": mk_event(ra), "audit_log": Canc(),
             "log": Canc(), "actor_ref": "probe", "actor": "probe", "source": "probe"}
    kw = {}
    for n, p in sig.parameters.items():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if n in cands:
            kw[n] = cands[n]
        elif p.default is p.empty:
            raise AssertionError("unknown required param %s" % n)
    try:
        fn(**kw)
    except asyncio.CancelledError:
        return True, "CancelledError propagated"
    raise AssertionError("CancelledError swallowed")


def c4():
    ca = imp("openminion.modules.controlplane.runtime.audit")
    cls = getattr(ca, "ControlPlaneAuditLog", None)
    if cls is None:
        raise AssertionError("no durable adapter class")
    ra = imp("openminion.modules.runtime.audit")
    store = FakeStore()
    ad = cls(lambda: store)
    ad.append(mk_event(ra))
    list(ad.iter_records())
    if store.put_calls != 1 or store.list_calls < 1:
        raise AssertionError("store calls put=%d list=%d" % (store.put_calls, store.list_calls))
    return True, "put=%d list=%d" % (store.put_calls, store.list_calls)


def c5():
    ca = imp("openminion.modules.controlplane.runtime.audit")
    cls = getattr(ca, "ControlPlaneAuditLog", None)
    if cls is None:
        raise AssertionError("no durable adapter class")
    ra = imp("openminion.modules.runtime.audit")
    store = FakeStore()
    ev = mk_event(ra, artifact_refs=("a1",))
    cls(lambda: store).append(ev)
    store2 = FakeStore(rows=store.rows)
    recs = list(cls(lambda: store2).iter_records())
    flat = [r[1] if isinstance(r, tuple) and len(r) == 2 else r for r in recs]
    got = [e for e in flat if getattr(e, "trace_id", None) == "t1"]
    if not got:
        raise AssertionError("not read back, rows=%d" % len(flat))
    g = got[0]
    bad = [f for f in ("kind", "actor_ref", "target_ref", "trace_id", "session_id",
                       "policy_ref", "redaction_mode", "immutable", "aggregate")
           if getattr(g, f, "<m>") != getattr(ev, f)]
    if bad:
        raise AssertionError("mismatch %s" % bad)
    return True, "read back after restart, fields ok"


def c6():
    ca = imp("openminion.modules.controlplane.runtime.audit")
    cls = getattr(ca, "ControlPlaneAuditLog", None)
    if cls is None:
        raise AssertionError("no durable adapter class")
    ra = imp("openminion.modules.runtime.audit")
    store = FakeStore()
    ad = cls(lambda: store)
    ad.append(mk_event(ra, trace_id="t1", session_id="s1", aggregate=False))
    ad.append(mk_event(ra, trace_id="", session_id="", aggregate=True))
    recs = list(cls(lambda: FakeStore(rows=store.rows)).iter_records())
    flat = [r[1] if isinstance(r, tuple) and len(r) == 2 else r for r in recs]
    per = [e for e in flat if getattr(e, "trace_id", None) == "t1"]
    agg = [e for e in flat if getattr(e, "aggregate", False)]
    if not per or not agg:
        raise AssertionError("per=%d agg=%d" % (len(per), len(agg)))
    return True, "per-trace=%d aggregate=%d" % (len(per), len(agg))


run("rA", "recon manager surface", rA)
run("rB", "recon safety surface", rB)
run("rC", "recon runtime audit helpers", rC)
run("rD", "recon controlplane store", rD)
run("c1", "durable audit adapter present", c1, bug_specific=True)
run("c2", "ordinary sink failure swallowed", c2, bug_specific=True)
run("c3", "cancellation propagated", c3, bug_specific=True)
run("c4", "adapter uses controlplane store", c4)
run("c5", "durable readback after restart", c5)
run("c6", "per-trace and aggregate records", c6)
print("DONE")

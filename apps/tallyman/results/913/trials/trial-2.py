#!/usr/bin/env python3
"""Recon trial (temporary): compact facts about the installed release."""
from __future__ import annotations

import importlib
import inspect
import json
import os
import re
import sys
import traceback

import openminion

PKG = os.path.dirname(os.path.abspath(openminion.__file__))


def emit(cid, claim, passed, observed, bug_specific=False, scope="here"):
    obs = " ".join(str(observed).split())
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(passed),
                                 "observed": obs, "bug_specific": bool(bug_specific),
                                 "scope": scope}), flush=True)


def run(cid, claim, fn):
    try:
        r = fn()
        passed, observed = r if isinstance(r, tuple) else (bool(r), "ok")
        emit(cid, claim, passed, observed)
    except Exception as exc:
        emit(cid, claim, False, "n/a: %s" % type(exc).__name__)


def imp(n):
    return importlib.import_module(n)


def path(rel):
    return os.path.join(PKG, rel)


def src(rel):
    try:
        with open(path(rel), "r", encoding="utf-8", errors="replace") as fh:
            return fh.read()
    except Exception:
        return ""


def chunk(s, i, n=110):
    s = " ".join(str(s).split())
    return s[i * n:(i + 1) * n] or ("<empty>" if i else "")


IDENT = re.compile(r"[A-Za-z_][A-Za-z_0-9]{2,}")


def tokens(text, limit=40):
    seen = []
    for t in IDENT.findall(text):
        if t not in seen:
            seen.append(t)
    return ",".join(seen[:limit])


def mgr():
    return imp("openminion.services.runtime.manager").AgentRuntimeManager


def safety():
    return imp("openminion.modules.brain.runtime.safety").SafetyService


def r_m1():
    sig = inspect.signature(mgr().__init__)
    names = [n for n in sig.parameters if n != "self"]
    return True, chunk("mgr_params=" + ",".join(names))


def r_m2():
    sig = inspect.signature(safety().__init__)
    names = [n for n in sig.parameters if n != "self"]
    return True, chunk("safety_params=" + ",".join(names))


def r_m3():
    f = mgr().kill_switch
    s = str(inspect.signature(f))
    return True, chunk("mgr_kill=%s async=%s" % (s, inspect.iscoroutinefunction(f)))


def r_m4():
    f = safety().kill
    s = str(inspect.signature(f))
    return True, chunk("safety_kill=%s async=%s" % (s, inspect.iscoroutinefunction(f)))


def r_m5():
    text = "\n".join(l.strip() for l in src("services/runtime/manager.py").splitlines()
                     if "audit" in l.lower())
    return True, chunk("mgr_audit_tok=" + tokens(text))


def r_m6():
    text = "\n".join(l.strip() for l in src("services/runtime/manager.py").splitlines()
                     if "audit" in l.lower())
    return True, chunk("mgr_audit_tok", 1)


def r_m7():
    text = "\n".join(l.strip() for l in src("modules/brain/runtime/safety.py").splitlines()
                     if "audit" in l.lower())
    return True, chunk("safety_audit_tok=" + tokens(text))


def r_m8():
    out = []
    for modname in ("openminion.modules.controlplane.runtime.store",
                    "openminion.modules.controlplane.storage.store",
                    "openminion.modules.controlplane",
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
                out.append("%s(%s)" % (name, ",".join(ps)))
    if not out:
        raise AssertionError("no store class")
    return True, chunk("stores=" + ";".join(out))


def r_m9():
    m = imp("openminion.modules.controlplane")
    fn = getattr(m, "build_controlplane_audit_log", None)
    if fn is None:
        raise AssertionError("no builder")
    return True, chunk("builder=%s" % inspect.signature(fn))


def r_m10():
    names = [n for n in dir(mgr()) if not n.startswith("_")]
    return True, chunk("mgr_methods=" + ",".join(names))


def r_m11():
    body = src("modules/controlplane/runtime/store.py") + src("modules/controlplane/storage/store.py")
    low = body.lower()
    return True, chunk("pg=%s sqlite=%s env=%s" % ("postgres" in low, "sqlite" in low,
                                                   "database_url" in low or "dsn" in low))


def r_m12():
    m = imp("openminion.modules.controlplane.runtime.audit")
    fn = getattr(m, "_audit_record", None)
    if fn is None:
        raise AssertionError("no _audit_record")
    return True, chunk("rec=" + " ".join(inspect.getsource(fn).split()))


def r_m13():
    m = imp("openminion.modules.controlplane.runtime.audit")
    fn = getattr(m, "_audit_record", None)
    if fn is None:
        raise AssertionError("no _audit_record")
    return True, chunk("rec", 1)


def r_m14():
    text = "\n".join(l.strip() for l in src("services/runtime/manager.py").splitlines()
                     if "kill" in l.lower() or "cancel" in l.lower() or "active" in l.lower())
    return True, chunk("mgr_kill_tok=" + tokens(text, 60))


run("m1", "mgr init params", r_m1)
run("m2", "safety init params", r_m2)
run("m3", "mgr kill signature", r_m3)
run("m4", "safety kill signature", r_m4)
run("m5", "mgr audit tokens", r_m5)
run("m6", "mgr audit tokens 2", r_m6)
run("m7", "safety audit tokens", r_m7)
run("m8", "controlplane stores", r_m8)
run("m9", "audit log builder", r_m9)
run("m10", "mgr methods", r_m10)
run("m11", "store backend", r_m11)
run("m12", "audit record mapping", r_m12)
run("m13", "audit record mapping 2", r_m13)
run("m14", "mgr kill tokens", r_m14)
print("DONE")

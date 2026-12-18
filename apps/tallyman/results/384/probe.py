#!/usr/bin/env python3
"""Contract discovery on the installed openminion release (no model calls)."""
import inspect, json, os, re
import openminion

V = getattr(openminion, "__version__", "?")

def clip(s, n=280):
    s = re.sub(r"\s+", " ", str(s)).strip()
    return s[:n]

def emit(cid, claim, observed, ok=True):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
          "observed": clip(observed, 300), "bug_specific": False, "scope": "here"}), flush=True)

def src_of(obj):
    try:
        return inspect.getsource(obj)
    except Exception as e:
        return "ERR " + str(e)

ROOT = os.path.dirname(os.path.abspath(openminion.__file__))
PYFILES = []
for dp, dn, fn in os.walk(ROOT):
    dn[:] = [d for d in dn if d != "__pycache__"]
    for f in fn:
        if f.endswith(".py"):
            PYFILES.append(os.path.join(dp, f))
BLOBS = {}
for p in PYFILES:
    try:
        BLOBS[os.path.relpath(p, ROOT)] = open(p, encoding="utf-8", errors="ignore").read()
    except Exception:
        pass

def lines_with(pattern, limit=4, width=110):
    out = []
    rx = re.compile(pattern)
    for rel, s in sorted(BLOBS.items()):
        for i, ln in enumerate(s.splitlines(), 1):
            if rx.search(ln):
                out.append("%s:%d:%s" % (rel, i, ln.strip()[:width]))
                if len(out) >= limit:
                    return out
    return out

# e1: the run_state mapping used by the gateway turn flow
try:
    from openminion.services.gateway.turn import flow_models as FM
    emit("e1", "_response_run_state source", clip(src_of(FM._response_run_state), 290))
except Exception as e:
    emit("e1", "_response_run_state source", "ERR " + repr(e))

# e2: public result model + public runs reader signature
try:
    import dataclasses
    from openminion.api.agent import AgentRunResult
    try:
        flds = [f.name for f in dataclasses.fields(AgentRunResult)]
    except Exception:
        flds = sorted(getattr(AgentRunResult, "__annotations__", {}))
    from openminion.api.queries.runs import list_runs
    emit("e2", "AgentRunResult fields and list_runs signature",
         "fields=" + ",".join(flds) + " sig=list_runs" + clip(inspect.signature(list_runs), 130))
except Exception as e:
    emit("e2", "AgentRunResult fields and list_runs signature", "ERR " + repr(e))

# e3: run_state / error_code vocabulary in the installed package
try:
    st, ec = set(), set()
    for s in BLOBS.values():
        for m in re.finditer(r"run_state[\"']?\s*[:=]\s*[\"']([a-z_]+)[\"']", s):
            st.add(m.group(1))
        for m in re.finditer(r"error_code[\"']?\s*[:=]\s*[\"']([A-Za-z_]+)[\"']", s):
            ec.add(m.group(1))
    emit("e3", "run_state and error_code vocabulary",
         "states=" + ",".join(sorted(st)) + " codes=" + ",".join(sorted(ec)) +
         " || " + " || ".join(lines_with(r"run_state\s*=\s*[\"']", 2, 70)))
except Exception as e:
    emit("e3", "run_state and error_code vocabulary", "ERR " + repr(e))

# e4: cancel / approval / timeout entry points
try:
    from openminion.api.runtime import APIRuntime
    rt = [n for n in dir(APIRuntime) if not n.startswith("_") and
          re.search(r"cancel|stop|abort|approval|timeout|run", n, re.I)]
    def modsig(modname, names):
        out = []
        try:
            m = __import__(modname, fromlist=["*"])
        except Exception as e:
            return ["import-err " + repr(e)]
        for n in names:
            f = getattr(m, n, None)
            if f is None:
                continue
            try:
                out.append(n + str(inspect.signature(f))[:60])
            except Exception:
                out.append(n)
        return out
    ap = modsig("openminion.api.operations.approve_pending",
                [n for n in dir(__import__("openminion.api.operations.approve_pending", fromlist=["*"])) if not n.startswith("_")])
    ev = modsig("openminion.api.operations.events",
                [n for n in dir(__import__("openminion.api.operations.events", fromlist=["*"])) if not n.startswith("_")])
    emit("e4", "cancel approval timeout entry points",
         "APIRuntime:" + ",".join(rt) + " approve:" + ";".join(ap)[:80] + " events:" + ";".join(ev)[:70])
except Exception as e:
    emit("e4", "cancel approval timeout entry points", "ERR " + repr(e))

print("DONE")

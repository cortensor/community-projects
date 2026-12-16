#!/usr/bin/env python3
"""Discovery pass: learn the installed openminion public API. No model calls."""
import importlib, inspect, json, os, pkgutil, re, sys

def emit(cid, claim, observed):
    rec = {"id": cid, "claim": claim, "pass": True, "observed": str(observed)[:300],
           "bug_specific": False, "scope": "here"}
    print("CHECK " + json.dumps(rec), flush=True)

import openminion
ROOT = os.path.dirname(os.path.abspath(openminion.__file__))
emit("d0", "installed release version", "version=" + str(getattr(openminion, "__version__", "?")))

from openminion import Agent, tool
emit("d1", "Agent.__init__ signature", inspect.signature(Agent.__init__))
emit("d2", "Agent.run signature", inspect.signature(Agent.run))
emit("d3", "Agent public API names", ",".join(sorted(n for n in dir(Agent) if not n.startswith("_"))))
emit("d4", "tool decorator signature", inspect.signature(tool))

from openminion.api.queries import runs as R
emit("d5", "list_runs signature", inspect.signature(R.list_runs))
emit("d6", "api.queries.runs public names", ",".join(sorted(n for n in dir(R) if not n.startswith("_"))))

from openminion.api.agent import AgentRunResult
import dataclasses
try:
    fl = [f.name for f in dataclasses.fields(AgentRunResult)]
except Exception:
    fl = list(getattr(AgentRunResult, "model_fields", {}) or getattr(AgentRunResult, "__annotations__", {}))
emit("d7", "AgentRunResult fields", ",".join(fl))

from openminion.services.gateway.turn import flow_models as FM
try:
    emit("d8", "_response_run_state signature", inspect.signature(FM._response_run_state))
except Exception as e:
    emit("d8", "_response_run_state signature", "ERR " + str(e))
try:
    src = inspect.getsource(FM._response_run_state)
except Exception as e:
    src = "ERR " + str(e)
emit("d9", "_response_run_state source chunk 1", src[:300])
emit("d10", "_response_run_state source chunk 2", src[300:600])
emit("d11", "_response_run_state source chunk 3", src[600:900])

pyfiles = []
for dirpath, dirnames, filenames in os.walk(ROOT):
    dirnames[:] = [d for d in dirnames if d != "__pycache__"]
    for f in filenames:
        if f.endswith(".py"):
            pyfiles.append(os.path.join(dirpath, f))
emit("d12", "installed .py file count", len(pyfiles))

states, codes, cancel_defs, appr_defs, facts_files = set(), set(), [], [], []
for p in pyfiles:
    rel = os.path.relpath(p, ROOT)
    try:
        s = open(p, encoding="utf-8", errors="ignore").read()
    except Exception:
        continue
    for m in re.finditer(r"run_state[\"']?\s*[:=]\s*[\"']([a-z_]+)[\"']", s):
        states.add(m.group(1))
    for m in re.finditer(r"error_code[\"']?\s*[:=]\s*[\"']([A-Za-z_]+)[\"']", s):
        codes.add(m.group(1))
    for m in re.finditer(r"def\s+(cancel\w*)\s*\(([^)]*)\)", s):
        cancel_defs.append(rel + ":" + m.group(1) + "(" + m.group(2)[:50] + ")")
    for m in re.finditer(r"def\s+\w+\s*\([^)]*approv[^)]*\)", s, re.I):
        appr_defs.append(rel + ":" + m.group(0)[:90])
    if "event_run_facts" in s:
        facts_files.append(rel)
emit("d13", "run_state literal vocabulary", ",".join(sorted(states)))
emit("d14", "error_code literal vocabulary", ",".join(sorted(codes)))
emit("d15", "cancel defs 1", " || ".join(cancel_defs[:4]))
emit("d16", "cancel defs 2", " || ".join(cancel_defs[4:9]))
emit("d17", "approval defs", " || ".join(appr_defs[:4]))
emit("d18", "files mentioning event_run_facts", ",".join(facts_files[:6]))

try:
    s2 = inspect.getsource(R.list_runs)
except Exception as e:
    s2 = "ERR " + str(e)
emit("d19", "list_runs source chunk 1", s2[:300])
emit("d20", "list_runs source chunk 2", s2[300:600])
emit("d21", "list_runs source chunk 3", s2[600:900])

try:
    from openminion.api.queries import sessions as S
    emit("d22", "api.queries.sessions names", ",".join(sorted(n for n in dir(S) if not n.startswith("_"))))
except Exception as e:
    emit("d22", "api.queries.sessions names", "ERR " + str(e))

try:
    import openminion.api.operations as ops
    mods = [m.name for m in pkgutil.iter_modules(ops.__path__)]
    emit("d23", "api.operations modules", ",".join(mods))
    found = []
    for m in mods:
        try:
            mod = importlib.import_module("openminion.api.operations." + m)
        except Exception:
            continue
        for n in dir(mod):
            if "cancel" in n.lower() or "stop" in n.lower() or "abort" in n.lower():
                try:
                    sg = str(inspect.signature(getattr(mod, n)))
                except Exception:
                    sg = "?"
                found.append(f"operations.{m}.{n}{sg}")
    emit("d24", "cancel-like operations functions", " || ".join(found[:4]))
except Exception as e:
    emit("d23", "api.operations modules", "ERR " + str(e))

print("DONE")

#!/usr/bin/env python3
"""openminion #527 - stage 4: compact API discovery (short observed strings)."""
import importlib
import importlib.metadata as md
import inspect
import json
import pathlib
import platform
import re
import sys

import openminion

PKG = pathlib.Path(openminion.__file__).resolve().parent


def emit(cid, claim, ok, obs, bug=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok),
        "observed": str(obs)[:300],
        "bug_specific": bool(bug), "scope": scope,
    }), flush=True)


def scan(rx, prefixes=None, limit=200, maxlen=95):
    r = re.compile(rx)
    out = []
    for p in sorted(PKG.rglob("*.py")):
        rel = p.relative_to(PKG).as_posix()
        if prefixes and not any(rel.startswith(x) for x in prefixes):
            continue
        try:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        except Exception:
            continue
        for i, line in enumerate(lines, 1):
            s = line.strip()
            if r.search(s):
                out.append("%s:%d:%s" % (rel.split("/")[-1], i, s[:maxlen]))
                if len(out) >= limit:
                    return out
    return out


def sig_of(obj):
    try:
        return str(inspect.signature(obj))
    except Exception as exc:
        return "ERR %s" % exc


# 1. payload keys accepted by the ingress layer
keys = []
for h in scan(r'payload\.get\("([a-z_]+)"', ("api", "services/runtime"), limit=400):
    m = re.search(r'payload\.get\("([a-z_]+)"', h)
    if m and m.group(1) not in keys:
        keys.append(m.group(1))
emit("p1", "Turn payload keys are discovered.", True, ",".join(keys)[:75], False, "here")

# 2. dangerous tool declaration sites
dh = scan(r"dangerous", ("api", "services/runtime", "modules", "tools"), limit=40)
emit("p2", "Dangerous-tool declaration sites are discovered.", True,
     " || ".join(dh[:2])[:75], False, "here")

# 3. built-in tool modules
try:
    tl = [p.name for p in sorted((PKG / "tools").rglob("*.py"))]
    emit("p3", "Built-in tool modules are discovered.", True, ",".join(tl)[:75], False, "here")
except Exception as exc:
    emit("p3", "Built-in tool modules are discovered.", False, "ERR %s" % exc, False, "here")

# 4. approval resolution API
try:
    th = importlib.import_module("openminion.services.runtime.ingress.types").RuntimeTurnHandle
    emit("p4", "RuntimeTurnHandle approval API is discovered.", True,
         sig_of(th.resolve_approval)[:75], False, "here")
except Exception as exc:
    emit("p4", "RuntimeTurnHandle approval API is discovered.", False, "ERR %s" % exc, False, "here")

# 5/6. public run query signatures
try:
    rq = importlib.import_module("openminion.api.queries.runs")
    emit("p5", "list_runs signature is discovered.", True, sig_of(rq.list_runs)[:75], False, "here")
    emit("p6", "list_run_events signature is discovered.", True, sig_of(rq.list_run_events)[:75], False, "here")
except Exception as exc:
    emit("p5", "list_runs signature is discovered.", False, "ERR %s" % exc, False, "here")

# 7. approval event emission
ah = scan(r'phase.*requested|"approval"|type="approval"|approval_id',
          ("api/responses", "services/runtime/ingress", "services/runtime/events"), limit=30)
emit("p7", "Approval event emission sites are discovered.", True, " || ".join(ah[:2])[:75], False, "here")

# 8. scripted provider tool_calls format
try:
    import scripted_provider as spm
    txt = inspect.getsource(spm)
    hl = [l.strip() for l in txt.splitlines() if "tool_calls" in l][:3]
    emit("p8", "Scripted provider tool_calls format is discovered.", True,
         " | ".join(hl)[:75], False, "provider-scripted")
except Exception as exc:
    emit("p8", "Scripted provider tool_calls format is discovered.", False,
         "ERR %s" % exc, False, "provider-scripted")

# 9. terminal run status vocabulary
th2 = scan(r'run\.(completed|failed|cancelled|succeeded)"|"(completed|failed|cancelled)"',
           ("services/runtime", "api"), limit=30)
emit("p9", "Terminal run status vocabulary is discovered.", True, " || ".join(th2[:2])[:75], False, "here")

print("DONE", flush=True)

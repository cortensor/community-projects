#!/usr/bin/env python3
"""openminion #527 - stage 2: compact API discovery against the installed package."""
import importlib
import importlib.metadata as md
import inspect
import json
import pathlib
import re
import sys

import openminion

PKG = pathlib.Path(openminion.__file__).resolve().parent


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok),
        "observed": str(observed)[:300], "bug_specific": bool(bug_specific),
        "scope": scope,
    }), flush=True)


# read the whole installed tree once
SRC = {}
for p in sorted(PKG.rglob("*.py")):
    try:
        SRC[p.relative_to(PKG).as_posix()] = p.read_text(encoding="utf-8", errors="replace")
    except Exception:
        pass


def hits(rx, prefixes=("api", "services", "modules", "base"), limit=2, maxlen=28, fn=False):
    r = re.compile(rx)
    out = []
    for rel, txt in SRC.items():
        if not any(rel.startswith(s + "/") for s in prefixes):
            continue
        for i, line in enumerate(txt.splitlines(), 1):
            s = line.strip()
            if fn and not re.match(r"(async )?def |^class ", s):
                continue
            if r.search(s):
                out.append("%s:%d:%s" % (rel.split("/")[-1][:16], i, s[:maxlen]))
                if len(out) >= limit:
                    return out
    return out


def names(modname, attr):
    try:
        mod = importlib.import_module(modname)
        obj = getattr(mod, attr)
    except Exception as exc:
        return "ERR %s" % exc
    return ",".join(sorted(n for n in dir(obj) if not n.startswith("_")))


def sig(modname, attr):
    try:
        mod = importlib.import_module(modname)
        return str(inspect.signature(getattr(mod, attr)))
    except Exception as exc:
        return "ERR %s" % exc


emit("d1", "RuntimeTurnHandle public surface is discovered.",
     True, names("openminion.services.runtime.ingress.types", "RuntimeTurnHandle")[:70])
emit("d2", "Turn payload keys used by the ingress layer are discovered.",
     True, ";".join(hits(r"payload\[|payload\.get\(", ("services/runtime",), 3))[:70])
emit("d3", "Approval-related definitions are discovered.",
     True, ";".join(hits(r"approv", fn=True, limit=2, prefixes=("api", "services/runtime", "modules/brain")))[:70])
emit("d4", "Dangerous-tool declaration semantics are discovered.",
     True, ";".join(hits(r"dangerous", limit=2, prefixes=("modules/tool", "modules/brain", "services/runtime")))[:70])
emit("d5", "Tool registration/exposure entry points are discovered.",
     True, ";".join(hits(r"def [a-z_]*tool|def [a-z_]*profile", fn=True, limit=2, prefixes=("api/core",)))[:70])
emit("d6", "Public run query signatures are discovered.",
     True, (sig("openminion.api.queries.runs", "list_runs") + " " + sig("openminion.api.queries.runs", "list_run_events"))[:70])
print("DONE", flush=True)

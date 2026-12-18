#!/usr/bin/env python3
"""DISCOVERY 3: fingerprints + ownership/resolve markers + public API of openminion.tools.exec."""
import hashlib, inspect, json, os, re

def emit(cid, claim, ok, observed, bug=False, scope="here"):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
          "observed": str(observed)[:300], "bug_specific": bug, "scope": scope}), flush=True)

execdir = None
try:
    import openminion.tools as T
    execdir = os.path.join(os.path.dirname(os.path.abspath(T.__file__)), "exec")
    parts = []
    for fn in sorted(os.listdir(execdir)):
        if fn.endswith(".py"):
            with open(os.path.join(execdir, fn), "rb") as fh:
                parts.append(fn[:-3][:7] + ":" + hashlib.sha256(fh.read()).hexdigest()[:3])
    emit("hashes", "exec module fingerprints", True, " ".join(parts))
except Exception as e:
    emit("hashes", "exec module fingerprints", False, f"err {e}")

try:
    hits = []
    for fn in sorted(os.listdir(execdir)):
        if not fn.endswith(".py"):
            continue
        with open(os.path.join(execdir, fn), encoding="utf-8") as fh:
            for i, l in enumerate(fh.read().splitlines()):
                if re.search(r"coreutils|cargo|\buid\b|owner|\broot\b|st_mode|resolve|realpath", l):
                    hits.append(f"{fn[:-3][:4]}:{i+1}:{l.strip()[:58]}")
    emit("pmark", "ownership/resolve markers", True, " | ".join(hits)[:290])
except Exception as e:
    emit("pmark", "ownership/resolve markers", False, f"err {e}")

try:
    import openminion.tools.exec.plugin as PLG
    import openminion.tools.exec.policy as POL
    out = []
    for mod, tag in ((PLG, "PLG"), (POL, "POL")):
        for n in dir(mod):
            if n.startswith("_"):
                continue
            o = getattr(mod, n)
            if inspect.isclass(o):
                ms = [m for m in dir(o) if not m.startswith("_") and callable(getattr(o, m, None))]
                out.append(f"{tag}.{n}=" + ",".join(ms)[:44])
            elif inspect.isfunction(o):
                out.append(f"{tag}.{n}()")
    emit("papi", "public API", True, " ".join(out)[:290])
except Exception as e:
    emit("papi", "public API", False, f"err {e}")

print("DONE", flush=True)

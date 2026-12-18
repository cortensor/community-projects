#!/usr/bin/env python3
"""Recon 3: shipped tests + exact #660 diff hunks."""
import difflib
import importlib.util
import json
import pathlib
import traceback

def emit(cid, claim, ok, obs, bug=False, scope="here"):
    obs = str(obs)
    if len(obs) > 230:
        obs = obs[:230]
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
                                "observed": obs, "bug_specific": bool(bug),
                                "scope": scope}), flush=True)

def run(cid, claim, fn, bug=False, scope="here"):
    try:
        ok, obs = fn()
        emit(cid, claim, ok, obs, bug, scope)
    except Exception:
        emit(cid, claim, False, "EXC " + traceback.format_exc()[-220:], bug, scope)

BASE = pathlib.Path("C:/Users/egori/.cache/tallyman/envs")
PREV = BASE / "om-0.1.18" / "Lib" / "site-packages" / "openminion"
FIX = BASE / "om-0.1.19" / "Lib" / "site-packages" / "openminion"
SP = BASE / "om-0.1.19" / "Lib" / "site-packages"

def c1():
    spec = importlib.util.find_spec("tests")
    sp = str(spec.origin) if spec else "NONE"
    api_dir = SP / "tests" / "api"
    names = sorted(p.name for p in api_dir.iterdir()) if api_dir.is_dir() else []
    return True, "tests_spec=%s api=%s" % (sp, ",".join(names)[:120])

run("c1", "recon: are published regression tests shipped in the wheel", c1)

def c2():
    rel = ["modules/brain/loop/tools/duplicate_batch.py",
           "modules/brain/loop/tools/budget_control.py"]
    out = []
    for r in rel:
        a = (PREV / r).read_text(encoding="utf-8", errors="replace").splitlines()
        b = (FIX / r).read_text(encoding="utf-8", errors="replace").splitlines()
        for line in difflib.unified_diff(a, b, lineterm="", n=0):
            if line.startswith(("+++", "---", "@@")):
                continue
            s = line.strip()
            if s.startswith("+"):
                out.append(r.split("/")[-1][0] + "+" + s[1:].strip())
    return True, " ;; ".join(out)[:225]

run("c2", "recon: added lines in the two closeout modules (0.1.18 -> 0.1.19)", c2)

print("DONE")

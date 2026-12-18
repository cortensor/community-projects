#!/usr/bin/env python3
"""Recon 2: diff the two published installs to locate the #660 fix."""
import ast
import difflib
import json
import pathlib
import traceback

def emit(cid, claim, ok, obs, bug=False, scope="here"):
    obs = str(obs)
    if len(obs) > 285:
        obs = obs[:285]
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
                                "observed": obs, "bug_specific": bool(bug),
                                "scope": scope}), flush=True)

def run(cid, claim, fn, bug=False, scope="here"):
    try:
        ok, obs = fn()
        emit(cid, claim, ok, obs, bug, scope)
    except Exception:
        emit(cid, claim, False, "EXC " + traceback.format_exc()[-275:], bug, scope)

BASE = pathlib.Path("C:/Users/egori/.cache/tallyman/envs")

def env(ver):
    return BASE / ("om-" + ver) / "Lib" / "site-packages" / "openminion"

PREV = env("0.1.18")
FIX = env("0.1.19")

def changed():
    p = {f.relative_to(PREV).as_posix(): f for f in PREV.rglob("*") if f.is_file()}
    q = {f.relative_to(FIX).as_posix(): f for f in FIX.rglob("*") if f.is_file()}
    out = []
    for k in sorted(set(p) | set(q)):
        if k not in p:
            out.append("NEW " + k)
        elif k not in q:
            out.append("DEL " + k)
        else:
            try:
                if p[k].read_bytes() != q[k].read_bytes():
                    out.append("MOD " + k)
            except Exception:
                pass
    return out

def c1():
    ch = changed()
    py = [c for c in ch if c.endswith(".py")]
    obs = "changed=%d py=%d | %s" % (len(ch), len(py), " ; ".join(py[:9]))
    obs += " | testsdir=%s" % ("tests" in [d.name for d in FIX.parent.iterdir()])
    return True, obs

run("c1", "recon: files changed between 0.1.18 and 0.1.19", c1)

def diff_lines():
    p = {f.relative_to(PREV).as_posix(): f for f in PREV.rglob("*.py")}
    q = {f.relative_to(FIX).as_posix(): f for f in FIX.rglob("*.py")}
    out = []
    for k in sorted(set(p) & set(q)):
        try:
            a = p[k].read_text(encoding="utf-8", errors="replace").splitlines()
            b = q[k].read_text(encoding="utf-8", errors="replace").splitlines()
        except Exception:
            continue
        if a == b:
            continue
        for line in difflib.unified_diff(a, b, lineterm="", n=1):
            if line.startswith(("+++", "---", "@@")):
                continue
            out.append(k.split("/")[-1] + "| " + line.strip())
    return out

DL = None

def c2():
    global DL
    DL = diff_lines()
    hits = [l for l in DL if "steer" in l.lower()]
    return True, " ;; ".join(hits[:11])[:280]

run("c2", "recon: steer-related diff lines between releases", c2)

def c3():
    hits = [l for l in (DL or []) if "steer" not in l.lower()]
    return True, " ;; ".join(hits[:11])[:280]

run("c3", "recon: remaining diff lines between releases", c3)

def c4():
    names = []
    for f in sorted(FIX.rglob("*.py")):
        try:
            tree = ast.parse(f.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            continue
        rel = f.relative_to(FIX).as_posix()[:-3].replace("/", ".")
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                if "steer" in node.name.lower():
                    names.append(rel.split(".")[-3:] and ".".join(rel.split(".")[-3:]) + "." + node.name)
    return True, "; ".join(names[:12])[:280]

run("c4", "recon: steering definitions in 0.1.19", c4)

print("DONE")

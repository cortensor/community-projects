#!/usr/bin/env python3
"""Trial 2: locate the published openminion SOURCE artifact on the host."""
import importlib.metadata as md
import json
import os
import sys
import tarfile
import time
import zipfile
from pathlib import Path

VERSION = md.version("openminion")


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok),
        "observed": str(observed).replace("\n", " ").replace("\r", " ")[:300],
        "bug_specific": bool(bug_specific), "scope": scope,
    }), flush=True)


def guarded(cid, claim, fn, bug_specific=False, default_scope="here"):
    try:
        res = fn()
        if isinstance(res, tuple):
            ok, obs = res[0], res[1]
            scope = res[2] if len(res) > 2 else default_scope
        else:
            ok, obs, scope = res, "", default_scope
    except Exception as exc:
        ok, obs, scope = False, "EXC %s: %s" % (type(exc).__name__, exc), default_scope
    emit(cid, claim, ok, obs, bug_specific, scope)


D = {"hits": [], "archives": [], "notes": [], "root": None, "trees": {}}


def listdir(path, depth=2, limit=120):
    out = []
    if not os.path.isdir(path):
        return out
    base = Path(path)
    try:
        for dirpath, dirnames, filenames in os.walk(path):
            rel = Path(dirpath).relative_to(base)
            if len(rel.parts) > depth:
                dirnames[:] = []
                continue
            for d in sorted(dirnames):
                out.append(str(Path(dirpath, d).relative_to(base)))
            if len(out) > limit:
                return out[:limit]
    except Exception as exc:
        D["notes"].append("listdir %s: %s" % (path, exc))
    return out[:limit]


PRUNE = {"node_modules", ".git", "__pycache__", "site-packages", "Lib", "lib",
         "include", "Scripts", "Windows", "System32", "$Recycle.Bin",
         "Application Data", "Cookies", "Microsoft", "Temp", "tmp",
         "Program Files", "Program Files (x86)", "ProcData", "Recovery"}

TARGETS = {"services_layout.py", "services_owner_layout.tsv",
           "test_validate_services_layout.py"}

DEADLINE = time.time() + 150


def candidate_roots():
    roots = []
    p = os.path.abspath(sys.executable)
    for _ in range(5):
        roots.append(p)
        p = os.path.dirname(p)
    for env in ("USERPROFILE", "HOME", "LOCALAPPDATA"):
        v = os.environ.get(env)
        if v:
            roots += [v, os.path.join(v, ".cache"),
                      os.path.join(v, ".cache", "tallyman"),
                      os.path.join(v, "pip", "Cache"),
                      os.path.join(v, "Desktop", "projects")]
    roots += [r"C:\Users\egori", r"C:\Users\egori\.cache",
              r"C:\Users\egori\.cache\tallyman",
              r"C:\Users\egori\AppData\Local\pip\Cache",
              r"C:\Users\egori\Desktop\projects"]
    seen, out = set(), []
    for r in roots:
        if r and r not in seen and os.path.isdir(r):
            seen.add(r)
            out.append(r)
    return out


def search():
    for root in candidate_roots():
        if time.time() > DEADLINE:
            D["notes"].append("deadline reached")
            return
        for dirpath, dirnames, filenames in os.walk(root):
            if time.time() > DEADLINE:
                D["notes"].append("deadline reached in %s" % root)
                return
            dirnames[:] = [d for d in dirnames if d not in PRUNE]
            for fn in filenames:
                full = os.path.join(dirpath, fn)
                if fn in TARGETS:
                    D["hits"].append(full)
                low = fn.lower()
                if low.startswith("openminion-0.1.2") and low.endswith(
                        (".tar.gz", ".tgz", ".whl", ".zip", ".tar")):
                    D["archives"].append(full)


def archive_scan():
    """Look inside cached archives for a source tree carrying the validator."""
    pipcache = os.path.join(os.environ.get("LOCALAPPDATA", ""), "pip", "Cache")
    bases = [b for b in (pipcache,) if b and os.path.isdir(b)]
    for b in bases:
        for dirpath, dirnames, filenames in os.walk(b):
            if time.time() > DEADLINE:
                return
            dirnames[:] = [d for d in dirnames if d not in PRUNE]
            for fn in filenames:
                full = os.path.join(dirpath, fn)
                try:
                    if os.path.getsize(full) > 200 * 1024 * 1024:
                        continue
                    with open(full, "rb") as fh:
                        magic = fh.read(2)
                    if magic == b"\x1f\x8b":
                        try:
                            with tarfile.open(full) as tf:
                                names = tf.getnames()
                        except Exception:
                            continue
                        if any(n.replace("\\", "/").endswith("scripts/validate/services_layout.py") for n in names):
                            D["archives"].append("SOURCETAR " + full)
                    elif magic == b"PK":
                        try:
                            with zipfile.ZipFile(full) as zf:
                                names = zf.namelist()
                        except Exception:
                            continue
                        if any(n.replace("\\", "/").endswith("scripts/validate/services_layout.py") for n in names):
                            D["archives"].append("SOURCEZIP " + full)
                except Exception:
                    continue


def find_source():
    for h in D["hits"]:
        p = Path(h)
        if p.name == "services_layout.py" and p.parent.name == "validate":
            D["root"] = p.parent.parent.parent
            return
    for h in D["hits"]:
        p = Path(h)
        if p.name == "services_owner_layout.tsv":
            D["root"] = p.parent.parent.parent
            return
    for h in D["hits"]:
        p = Path(h)
        if p.name == "test_validate_services_layout.py":
            D["root"] = p.parent.parent.parent
            return


def c1():
    return (True, "openminion==%s cwd=%s" % (VERSION, os.getcwd()), "here")


def c2():
    t = listdir(r"C:\Users\egori\.cache\tallyman", depth=2, limit=60)
    return (True, "tallyman_cache: " + ", ".join(t[:28]), "here")


def c3():
    ws = r"C:\Users\egori\Desktop\projects\tallyman\.openminion-slots-b\1"
    t = listdir(ws, depth=2, limit=50)
    return (True, "workspace: " + ", ".join(t[:24]), "here")


def c4():
    pc = os.path.join(os.environ.get("LOCALAPPDATA", ""), "pip", "Cache")
    t = listdir(pc, depth=2, limit=40)
    return (True, "pip_cache=%s exists=%s entries: %s" % (pc, os.path.isdir(pc), ", ".join(t[:14])), "here")


def c5():
    return (bool(D["hits"]), "target_file_hits=%d: %s" % (len(D["hits"]), " | ".join(D["hits"][:4])), "here")


def c6():
    return (bool(D["archives"]), "archive_hits=%d: %s" % (len(D["archives"]), " | ".join(D["archives"][:4])), "here")


def c7():
    base = os.path.dirname(os.path.dirname(os.path.abspath(sys.executable)))
    bp = os.path.join(base, "python.exe")
    has = os.path.isfile(bp)
    return (True, "base_python=%s exists=%s site=%s" % (bp, has, base), "here")


def c8():
    return (D["root"] is not None,
            "source_root=%s" % (D["root"] if D["root"] else "NONE"), "here")


try:
    search()
    archive_scan()
    find_source()
except Exception as exc:
    D["notes"].append("EXC %s: %s" % (type(exc).__name__, exc))

guarded("c1", "The installed release under test is identified by version.", c1)
guarded("c2", "The harness cache layout is known so the published source can be located.", c2)
guarded("c3", "The task workspace layout is known.", c3)
guarded("c4", "The pip cache is known so a cached published sdist can be located.", c4)
guarded("c5", "The published source tree containing scripts/validate/services_layout.py can be located on this host.", c5)
guarded("c6", "A published source archive (sdist) carrying the validator can be located on this host.", c6)
guarded("c7", "The base interpreter is available for tooling.", c7)
guarded("c8", "A usable published source root is established for the validator and its test module.", c8)
print("DONE")

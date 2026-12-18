#!/usr/bin/env python3
"""Discovery: diff the two published release trees to locate the fix footprint."""
import difflib
import hashlib
import importlib.metadata as md
import json
import os
import sys
from pathlib import Path

import openminion

PKG = Path(openminion.__file__).parent


def emit(cid, claim, ok, obs):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
                                 "observed": str(obs), "bug_specific": False,
                                 "scope": "here"}), flush=True)


def guard(cid, claim, fn):
    try:
        ok, obs = fn()
    except Exception as exc:
        ok, obs = False, f"{type(exc).__name__}: {exc}"
    emit(cid, claim, ok, obs)


def env_root():
    for p in sys.path:
        if "site-packages" in p and Path(p, "openminion", "__init__.py").is_file():
            return Path(p).parent.parent.parent
    return Path(sys.prefix)


def pkg_root_of(env):
    for p in env.rglob("openminion"):
        if p.is_dir() and (p / "__init__.py").is_file():
            return p
    return None


def tree(root):
    out = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.suffix in (".py", ".md", ".json", ".toml", ".txt"):
            try:
                out[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
            except Exception:
                pass
    return out


def d1():
    cur_env = env_root()
    cur = pkg_root_of(cur_env)
    base = cur_env.parent
    sibs = [e for e in base.glob("om-*") if e != cur_env]
    if not sibs or cur is None:
        return False, f"cur_env={cur_env} siblings={[str(s) for s in sibs]}"
    sib = pkg_root_of(sibs[0])
    if sib is None:
        return False, f"no pkg in sibling {sibs[0]}"
    a, b = tree(cur), tree(sib)
    added = sorted(set(a) - set(b))
    removed = sorted(set(b) - set(a))
    mod = sorted(k for k in set(a) & set(b) if a[k] != b[k])
    return True, (f"cur={cur_env.name} sib={sibs[0].name} added={len(added)} removed={len(removed)} "
                  f"modified={len(mod)}\nADD:{added[:12]}\nMOD:{mod[:20]}\nREM:{removed[:8]}")


def d2():
    cur_env = env_root()
    cur = pkg_root_of(cur_env)
    base = cur_env.parent
    sibs = [e for e in base.glob("om-*") if e != cur_env]
    if not sibs or cur is None:
        return False, "no sibling env"
    sib = pkg_root_of(sibs[0])
    if sib is None:
        return False, "no sibling pkg"
    a, b = tree(cur), tree(sib)
    mod = sorted(k for k in set(a) & set(b) if a[k] != b[k])
    picks = [k for k in mod if "delegation" in k.lower() or "handoff" in k.lower()]
    picks += [k for k in mod if k not in picks][:6]
    chunks = []
    for k in picks[:3]:
        ta = (cur / k).read_text(encoding="utf-8", errors="ignore").splitlines()
        tb = (sib / k).read_text(encoding="utf-8", errors="ignore").splitlines()
        dl = list(difflib.unified_diff(tb, ta, fromfile=f"0.1.20/{k}", tofile=f"0.1.21/{k}", lineterm="", n=1))
        chunks.append("\n".join(dl[:40]))
    return True, ("\n@@@\n".join(chunks))[:3500] or "no modified files"


def d3():
    rec = md.distribution("openminion").read_text("RECORD") or ""
    rows = [r for r in rec.splitlines() if r]
    h = {r.split(",")[0]: r.split(",")[1] for r in rows if len(r.split(",")) > 1}
    keys = [k for k in h if "delegation" in k.lower() or "example" in k.lower()]
    return True, f"RECORD entries={len(rows)} interesting={keys[:14]}"


guard("d1", "Delta summary between the two published release trees.", d1)
guard("d2", "Unified diff of the changed published files between releases.", d2)
guard("d3", "RECORD listing of delegation/example paths in the installed release.", d3)
print("DONE")

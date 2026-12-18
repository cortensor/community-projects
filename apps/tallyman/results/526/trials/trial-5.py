#!/usr/bin/env python3
"""Discovery: compact delta between the two published release trees."""
import hashlib
import inspect
import sys
from pathlib import Path

import openminion
from openminion import Agent

PKG = Path(openminion.__file__).parent
env_dir = None
for p in sys.path:
    if "site-packages" in p and Path(p, "openminion", "__init__.py").is_file():
        env_dir = Path(p).parent.parent
        break
envs = env_dir.parent if env_dir else None
sib = None
if envs:
    for e in sorted(envs.glob("om-*")):
        if e != env_dir:
            sib = e
            break


def tree(root):
    t = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.suffix in (".py", ".md", ".json", ".txt", ".toml"):
            try:
                t[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
            except Exception:
                pass
    return t


cur = tree(PKG)
print("CUR", env_dir.name if env_dir else "?", "files", len(cur), flush=True)
if sib:
    sp = sib / "Lib" / "site-packages" / "openminion"
    if not sp.is_dir():
        cands = [x for x in sib.rglob("openminion") if (x / "__init__.py").is_file()]
        sp = cands[0] if cands else None
    if sp:
        o = tree(sp)
        print("SIB", sib.name, "files", len(o), flush=True)
        print("ADDED", sorted(set(cur) - set(o))[:10], flush=True)
        print("REMOVED", sorted(set(o) - set(cur))[:10], flush=True)
        print("MODIFIED", sorted(k for k in set(cur) & set(o) if cur[k] != o[k])[:14], flush=True)
print("AGENTINIT", list(inspect.signature(Agent.__init__).parameters), flush=True)
print("AGENTRUN", list(inspect.signature(Agent.run).parameters), flush=True)
print("DONE")

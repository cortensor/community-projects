#!/usr/bin/env python3
"""Discovery: what does 0.1.21 publish for issue #526?"""
import hashlib
import importlib.metadata as md
import json
from pathlib import Path

import openminion

PKG = Path(openminion.__file__).parent


def emit(cid, claim, ok, obs):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
                                 "observed": str(obs)[:300], "bug_specific": False,
                                 "scope": "here"}), flush=True)


def guard(cid, claim, fn):
    try:
        ok, obs = fn()
    except Exception as exc:
        ok, obs = False, f"{type(exc).__name__}: {exc}"
    emit(cid, claim, ok, obs)


def d1():
    paths = [str(p) for p in (md.files("openminion") or [])]
    ex = [p for p in paths if "examples" in p.lower()]
    dl = [p for p in paths if p.endswith("delegation.py")]
    return True, f"examples={len(ex)} {ex[:5]} delegation_files={dl[:6]}"


def d2():
    out = []
    for p in [PKG / "api" / "handoff.py"]:
        for i, ln in enumerate(p.read_text(encoding="utf-8", errors="ignore").splitlines()):
            s = ln.strip()
            if any(k in s for k in ("class Handoff", "def build_delegate", "risk", "reversib", "side_effect", "scope")):
                out.append(f"{i + 1}:{s}")
    return bool(out), " ;; ".join(out)[:290] or "none"


def _tree(root):
    t = {}
    for p in sorted(root.rglob("*")):
        if p.is_file() and p.suffix in (".py", ".md", ".json", ".txt"):
            try:
                t[str(p.relative_to(root))] = hashlib.sha256(p.read_bytes()).hexdigest()
            except Exception:
                pass
    return t


def d3():
    base = Path.home() / ".cache" / "tallyman" / "envs"
    sibs = []
    if base.is_dir():
        for e in sorted(base.glob("om-*")):
            for cand in e.rglob("openminion"):
                if cand.is_dir() and (cand / "__init__.py").is_file():
                    sibs.append(cand)
    cur = _tree(PKG)
    out = []
    for s in sibs:
        if s == PKG:
            continue
        other = _tree(s)
        added = sorted(set(other) - set(cur))
        removed = sorted(set(cur) - set(other))
        mod = sorted(k for k in set(cur) & set(other) if cur[k] != other[k])
        out.append(f"{s.parent.name}: +{len(added)} -{len(removed)} ~{len(mod)} "
                   f"add={added[:4]} mod={mod[:6]}")
        break
    return bool(out), " ;; ".join(out)[:290] or f"no sibling env (found {len(sibs)})"


def d4():
    p = PKG / "cli" / "commands" / "agent" / "delegation.py"
    if not p.is_file():
        return False, "no cli/commands/agent/delegation.py"
    lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
    out = [f"{i + 1}:{l.strip()}" for i, l in enumerate(lines)
           if any(k in l.lower() for k in ("confirm", "deny", "pause", "approv", "waiting", "handoff"))]
    return bool(out), " ;; ".join(out)[:290]


guard("d1", "Distribution metadata lists example and delegation paths.", d1)
guard("d2", "api/handoff.py exposes the Handoff risk-declaration surface.", d2)
guard("d3", "The 0.1.20 -> 0.1.21 package delta identifies the published fix footprint.", d3)
guard("d4", "The shipped delegation command module shows confirmation/denial handling.", d4)
print("DONE")

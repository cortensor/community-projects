#!/usr/bin/env python3
"""Discovery: locate the published approval-callback contract."""
import inspect
import json
from pathlib import Path

import openminion

PKG = Path(openminion.__file__).parent


def emit(cid, claim, ok, obs, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
                                 "observed": str(obs)[:300], "bug_specific": bool(bug_specific),
                                 "scope": scope}), flush=True)


def guard(cid, claim, fn):
    try:
        ok, obs = fn()
    except Exception as exc:
        ok, obs = False, f"{type(exc).__name__}: {exc}"
    emit(cid, claim, ok, obs)


def scan(needles, limit=3):
    hits = []
    for p in sorted(PKG.rglob("*.py")):
        try:
            lines = p.read_text(encoding="utf-8", errors="ignore").splitlines()
        except Exception:
            continue
        for i, ln in enumerate(lines):
            if any(n in ln for n in needles):
                hits.append((str(p.relative_to(PKG)), i + 1, ln.strip()))
                if len(hits) >= limit:
                    return hits
    return hits


def d1():
    from openminion import Agent
    si = inspect.signature(Agent.__init__)
    sr = inspect.signature(Agent.run)
    ap = [n for n in list(si.parameters) + list(sr.parameters)
          if any(k in n for k in ("approv", "policy", "confirm", "callback"))]
    return bool(ap), "agent approval-ish params: " + (",".join(ap) or "NONE")


def d2():
    h = scan(["approval_callback"], 4)
    return bool(h), "; ".join(f"{a}:{b}" for a, b, _ in h) or "no approval_callback"


def d3():
    h = scan(["approval_callback"], 1)
    if not h:
        return False, "no approval_callback"
    f, i, _ = h[0]
    lines = (PKG / f).read_text(encoding="utf-8", errors="ignore").splitlines()
    ctx = " | ".join(l.strip() for l in lines[max(0, i - 6):i + 8])[:280]
    return True, ctx


def d4():
    h = scan(["allow_once", "allow_session"], 4)
    return bool(h), "; ".join(f"{a}:{b}" for a, b, _ in h) or "no allow_once"


def d5():
    from openminion.api import APIRuntime
    fc = inspect.signature(APIRuntime.from_config_path)
    from openminion import Agent
    sr = inspect.signature(Agent.run)
    return True, f"from_config_path{list(fc.parameters)} run{list(sr.parameters)}"


def d6():
    h = scan(["Policy confirmation", "pause", "waiting thread"], 4)
    return bool(h), "; ".join(f"{a}:{b}" for a, b, _ in h) or "no such vocabulary"


guard("d1", "Agent exposes an approval/policy callback parameter.", d1)
guard("d2", "The runtime package implements an approval callback.", d2)
guard("d3", "The approval callback call site shows its contract.", d3)
guard("d4", "The runtime vocabulary includes allow_once/allow_session answers.", d4)
guard("d5", "APIRuntime.from_config_path and Agent.run signatures.", d5)
guard("d6", "The runtime vocabulary includes confirmation/pause/waiting-thread wording.", d6)
print("DONE")

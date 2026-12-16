#!/usr/bin/env python3
"""RECON: compact map of the shipped fetch policy / core_http implementation."""
from __future__ import annotations

import inspect
import json
import os
import re


def emit(cid, observed):
    print("CHECK " + json.dumps({
        "id": cid, "claim": "recon", "pass": True,
        "observed": str(observed)[:290], "bug_specific": False, "scope": "here",
    }), flush=True)


from openminion.tools.fetch import policy as P
from openminion.tools.fetch.providers import core_http as C

# n3: join_redirect_url implementation (most important)
fn = None
for holder in (P, C):
    for n in dir(holder):
        if not n.startswith("_") and "join" in n.lower() and "redirect" in n.lower():
            fn = getattr(holder, n)
            break
    if fn is not None:
        break
if fn is None:
    prov = getattr(C, "provider", None)
    if prov is not None:
        for n in dir(prov):
            if not n.startswith("_") and ("join" in n.lower() or "redirect" in n.lower()):
                fn = getattr(prov, n)
                break
src = inspect.getsource(fn) if callable(fn) else "MISSING join_redirect_url"
emit("n3", re.sub(r"\s+", " ", src)[:290])

# n5: core_http redirect region
path = inspect.getsourcefile(C)
lines = open(path, encoding="utf-8").read().splitlines()
idx = [i for i, l in enumerate(lines)
       if "join_redirect_url" in l or "urljoin" in l or "Location" in l]
out = []
for i in idx[:3]:
    seg = ["%d:%s" % (j + 1, lines[j].strip())
           for j in range(max(0, i - 5), min(len(lines), i + 4)) if lines[j].strip()]
    out.append("; ".join(seg))
emit("n5", " ~ ".join(out)[:290])

# n4: enforce_url_policy key lines
psrc = inspect.getsource(P.enforce_url_policy)
keep = [l.strip() for l in psrc.splitlines()
        if re.search(r"INVALID_URL|ValueError|\bport\b|getaddrinfo|urlsplit|urlparse|raise|def |whitespace|control", l)]
emit("n4", " ~ ".join(keep)[:290])

# n1: policy public names
emit("n1", "policy public: " + ",".join(sorted(n for n in dir(P) if not n.startswith("_")))[:230])

# n2: core_http public names
emit("n2", "core public: " + ",".join(sorted(n for n in dir(C) if not n.startswith("_")))[:230])

# n7: where are the fetch.get / fetch.head tool entry points?
pkgdir = os.path.dirname(os.path.dirname(os.path.abspath(P.__file__)))
hits = []
for root, dirs, files in os.walk(pkgdir):
    dirs[:] = [d for d in dirs if d != "__pycache__"]
    for f in files:
        if f.endswith(".py"):
            try:
                txt = open(os.path.join(root, f), encoding="utf-8", errors="replace").read()
            except OSError:
                continue
            if "fetch.get" in txt or "fetch.head" in txt:
                hits.append(os.path.relpath(os.path.join(root, f), pkgdir))
emit("n7", "files mentioning fetch.get/head: " + ",".join(sorted(set(hits))[:10])[:230])

# n6: plugin + interfaces public names
from openminion.tools.fetch import plugin as PL, interfaces as IF
emit("n6", "plugin: " + ",".join(sorted(n for n in dir(PL) if not n.startswith("_")))[:110]
     + " || iface: " + ",".join(sorted(n for n in dir(IF) if not n.startswith("_")))[:110])

print("DONE")

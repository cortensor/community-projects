#!/usr/bin/env python3
"""EXPLORATORY run (not the final probe): dump shipped source of the fetch
policy / core HTTP provider so the final acceptance checks match the real API."""
from __future__ import annotations

import inspect
import json
import os


def emit(cid, claim, passed, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid,
        "claim": claim,
        "pass": bool(passed),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }), flush=True)


import openminion
from openminion.tools.fetch import policy as fetch_policy
from openminion.tools.fetch.providers.core_http import provider as core_http_provider

pkg_dir = os.path.dirname(os.path.abspath(openminion.__file__))
core_path = inspect.getsourcefile(type(core_http_provider))
policy_path = inspect.getsourcefile(fetch_policy)
core_lines = open(core_path, encoding="utf-8").read().splitlines()
policy_lines = open(policy_path, encoding="utf-8").read().splitlines()

counter = 0


def chunks(text, size=290):
    return [text[i:i + size] for i in range(0, len(text), size)]


def dump(prefix, text):
    global counter
    for ch in chunks(text):
        counter += 1
        emit("%s%02d" % (prefix, counter), "explore", True, ch, False, "here")


def region(lines, lineno, before=6, after=16):
    a = max(0, lineno - 1 - before)
    b = min(len(lines), lineno + after)
    return "\n".join("%d| %s" % (i + 1, lines[i]) for i in range(a, b))


emit("v00", "explore", True, "version=%s core=%s policy=%s" % (
    getattr(openminion, "__version__", "?"), os.path.basename(core_path),
    os.path.basename(policy_path)), False, "here")

for name, lines in (("core", core_lines), ("pol", policy_lines)):
    toks = ["urljoin", "join_redirect_url", "Location", "INVALID_URL", "ValueError",
            "enforce_url_policy", "def fetch", "_open_once", "def get", "def head",
            "getaddrinfo", "control", "whitespace"]
    m = {}
    for t in toks:
        hits = [i + 1 for i, l in enumerate(lines) if t in l]
        if hits:
            m[t] = hits[:8]
    emit("map" + name, "explore", True, json.dumps(m)[:290], False, "here")

for lineno in [i + 1 for i, l in enumerate(core_lines) if "Location" in l][:3]:
    dump("c", region(core_lines, lineno))
for lineno in [i + 1 for i, l in enumerate(core_lines) if "urljoin" in l][:3]:
    dump("j", region(core_lines, lineno))
for lineno in [i + 1 for i, l in enumerate(core_lines) if "join_redirect_url" in l][:3]:
    dump("k", region(core_lines, lineno))

for lineno in [i + 1 for i, l in enumerate(policy_lines) if l.startswith("def ")][:8]:
    dump("p", region(policy_lines, lineno, before=1, after=8))

hits = []
for root, _dirs, files in os.walk(pkg_dir):
    for f in files:
        if not f.endswith(".py"):
            continue
        fp = os.path.join(root, f)
        try:
            for i, l in enumerate(open(fp, encoding="utf-8", errors="replace")):
                if ("_invoke_fetch" in l or "def get(" in l or "def head(" in l
                        or "class FetchPlugin" in l or "FetchPlugin" in l):
                    hits.append("%s:%d| %s" % (os.path.relpath(fp, pkg_dir), i + 1, l.strip()[:150]))
        except OSError:
            pass
for h in hits[:25]:
    dump("f", h)

print("DONE")

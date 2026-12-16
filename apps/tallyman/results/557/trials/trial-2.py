#!/usr/bin/env python3
"""DISCOVERY 2: locate the 0.1.18 -> 0.1.19 difference in the exec allowlist path."""
import hashlib, json, os, re, sys

def emit(cid, claim, ok, observed, bug=False, scope="here"):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
          "observed": str(observed)[:300], "bug_specific": bug, "scope": scope}), flush=True)

def h4(data):
    return hashlib.sha256(data).hexdigest()[:4]

try:
    import openminion, openminion.tools
    pkgdir = os.path.dirname(os.path.dirname(os.path.abspath(openminion.__file__)))
    execdir = os.path.join(pkgdir, "tools", "exec")
    parts = []
    for fn in sorted(os.listdir(execdir)):
        if fn.endswith(".py"):
            with open(os.path.join(execdir, fn), "rb") as fh:
                parts.append(f"{fn[:-3]}={h4(fh.read())}")
    emit("exec_files", "sha256 prefix of every tools/exec module", True, ",".join(parts))
except Exception as e:
    emit("exec_files", "sha256 prefix of every tools/exec module", False, f"err {e}")

try:
    from openminion.tools.exec import constants as C
    safe = getattr(C, "EXEC_SAFE_BINS_DEFAULT", None)
    trusted = getattr(C, "EXEC_SAFE_BIN_TRUSTED_DIRS_DEFAULT", None)
    pol = open(os.path.join(execdir, "policy.py"), encoding="utf-8").read()
    emit("exec_defaults", "default safe bins and default trusted dirs", True,
         "safe=%s trusted=%s pol_core=%d" % (sorted(safe) if safe else None,
         sorted(trusted) if trusted else None, pol.count("coreutils")))
except Exception as e:
    emit("exec_defaults", "default safe bins and default trusted dirs", False, f"err {e}")

try:
    reg = open(os.path.join(pkgdir, "base", "config", "env", "registry.py"), encoding="utf-8").read()
    hits = [l.strip() for l in reg.splitlines() if "SAFE_BIN" in l or "safe_bin" in l or "TRUSTED" in l]
    emit("env_registry", "registry defaults for safe-bin trusted dirs", True,
         "hash=%s %s" % (h4(reg.encode()), " || ".join(hits)[:150]))
except Exception as e:
    emit("env_registry", "registry defaults for safe-bin trusted dirs", False, f"err {e}")

print("DONE", flush=True)

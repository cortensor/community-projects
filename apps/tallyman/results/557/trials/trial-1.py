#!/usr/bin/env python3
"""DISCOVERY probe for issue #557 (openminion exec allowlist / host exec)."""
import importlib, inspect, json, os, re, sys

def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    payload = {"id": cid, "claim": claim, "pass": bool(ok),
               "observed": str(observed)[:300],
               "bug_specific": bug_specific, "scope": scope}
    print("CHECK " + json.dumps(payload), flush=True)

PAT = re.compile(r"st_uid|getuid|owner|root|coreutils|cargo|resolve|symlink|realpath|trusted|allowlist|safe_bin|whoami", re.I)

# --- environment facts -------------------------------------------------
try:
    p = "/usr/bin/whoami"
    info = {"exists": os.path.exists(p), "islink": os.path.islink(p)}
    if os.path.exists(p):
        info["realpath"] = os.path.realpath(p)
        info["parent"] = os.path.dirname(os.path.realpath(p))
    emit("env_whoami", "whoami symlink layout on this host", True, json.dumps(info))
except Exception as e:
    emit("env_whoami", "whoami symlink layout on this host", False, f"err {e}")

try:
    d = "/usr/lib/cargo/bin/coreutils"
    info = {"exists": os.path.isdir(d)}
    if os.path.isdir(d):
        info["uid"] = os.stat(d).st_uid
        info["mode"] = oct(os.stat(d).st_mode)[-4:]
    info["usr_bin_uid"] = os.stat("/usr/bin").st_uid
    info["uname"] = " ".join(os.uname())
    emit("env_coreutils", "rust-coreutils dir presence/ownership on this host", True, json.dumps(info)[:290])
except Exception as e:
    emit("env_coreutils", "rust-coreutils dir presence/ownership on this host", False, f"err {e}")

# --- package facts -----------------------------------------------------
try:
    import openminion
    emit("pkg_version", "installed openminion version", True,
         f"v={getattr(openminion, '__version__', '?')} py={sys.version.split()[0]}")
except Exception as e:
    emit("pkg_version", "installed openminion version", False, f"import failed: {e}")

exec_dir = None
try:
    import openminion.tools as _t
    exec_dir = os.path.join(os.path.dirname(os.path.abspath(_t.__file__)), "exec")
    emit("pkg_files", "files shipped in openminion/tools/exec", True, ",".join(sorted(os.listdir(exec_dir))))
except Exception as e:
    emit("pkg_files", "files shipped in openminion/tools/exec", False, f"err: {e}")

if exec_dir and os.path.isdir(exec_dir):
    n = 0
    for fn in sorted(os.listdir(exec_dir)):
        if not fn.endswith(".py"):
            continue
        n += 1
        try:
            with open(os.path.join(exec_dir, fn), encoding="utf-8") as fh:
                lines = fh.read().splitlines()
        except Exception as e:
            emit(f"src_{fn}", f"read {fn}", False, f"err {e}")
            continue
        hits = [f"{i+1}:{l.strip()}" for i, l in enumerate(lines) if PAT.search(l)]
        blob = " | ".join(hits) or "none"
        for k in range(0, len(blob), 280):
            emit(f"src_{fn}_{k//280}", f"permission-relevant source lines in {fn} (chunk {k//280})",
                 True, blob[k:k+280])
        defs = [f"{i+1}:{l.strip()}" for i, l in enumerate(lines) if re.match(r"\s*(async )?def \w+", l)]
        dblob = " | ".join(defs) or "none"
        for k in range(0, len(dblob), 280):
            emit(f"def_{fn}_{k//280}", f"function definitions in {fn} (chunk {k//280})", True, dblob[k:k+280])

print("DONE", flush=True)

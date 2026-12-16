#!/usr/bin/env python3
"""DISCOVERY: dump the installed openminion exec-tool implementation surface."""
import json, os, re, sys, inspect

def emit(cid, claim, ok, observed, bug=False, scope="here"):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
          "observed": str(observed)[:300], "bug_specific": bug, "scope": scope}), flush=True)

pkgdir = None
try:
    import openminion
    pkgdir = os.path.dirname(os.path.abspath(openminion.__file__))
    emit("env", "release/platform/whoami resolution", True,
         "v=%s py=%s %s link=%s real=%s" % (getattr(openminion, "__version__", "?"),
          sys.version.split()[0], sys.platform, os.path.islink("/usr/bin/whoami"),
          os.path.realpath("/usr/bin/whoami")))
except Exception as e:
    emit("env", "release/platform/whoami resolution", False, "err %s" % e)

def compact(text):
    out = []
    for l in text.splitlines():
        s = l.strip()
        if not s or s.startswith("#"):
            continue
        out.append(s)
    return " ; ".join(out)

def dump(prefix, claim, rel, maxn):
    try:
        p = os.path.join(pkgdir, rel)
        if not os.path.exists(p):
            emit(prefix, claim, False, "missing %s" % rel)
            return
        with open(p, encoding="utf-8", errors="replace") as fh:
            txt = compact(fh.read())
        for i in range(0, len(txt), 300):
            k = i // 300
            if k >= maxn:
                break
            emit("%s%d" % (prefix, k), claim, True, txt[i:i+300])
    except Exception as e:
        emit(prefix, claim, False, "err %s" % e)

try:
    KEY = re.compile(r"safe_bin|trusted|host_exec|coreutils|cargo|st_uid|\buid\b|rust", re.I)
    hits = []
    for root, dirs, fs in os.walk(pkgdir):
        for f in sorted(fs):
            if not f.endswith(".py"):
                continue
            p = os.path.join(root, f)
            rel = os.path.relpath(p, pkgdir)
            try:
                with open(p, encoding="utf-8", errors="replace") as fh:
                    for i, l in enumerate(fh.read().splitlines(), 1):
                        if KEY.search(l):
                            hits.append("%s:%d:%s" % (rel, i, l.strip()[:90]))
            except Exception:
                pass
    txt = " | ".join(hits)
    for i in range(0, len(txt), 300):
        k = i // 300
        if k >= 14:
            break
        emit("key%d" % k, "allowlist/trusted-dir settings and fix markers", True, txt[i:i+300])
except Exception as e:
    emit("key", "allowlist/trusted-dir settings", False, "err %s" % e)

dump("const", "constants.py content", "tools/exec/constants.py", 5)
dump("cfg", "exec config.py content", "tools/exec/config.py", 8)
dump("iface", "exec interface.py content", "tools/exec/interface.py", 8)
dump("pol", "policy.py content", "tools/exec/policy.py", 14)
dump("plug", "plugin.py content", "tools/exec/plugin.py", 12)

try:
    import openminion.tools.exec.plugin as PLG
    import openminion.tools.exec.policy as POL
    out = []
    for mod, tag in ((PLG, "PLG"), (POL, "POL")):
        for n, o in vars(mod).items():
            if n.startswith("_"):
                continue
            if inspect.isclass(o):
                try:
                    s = str(inspect.signature(o.__init__))
                except Exception:
                    s = "()"
                out.append("%s.%s%s" % (tag, n, s[:44]))
            elif inspect.isfunction(o):
                out.append("%s.%s%s" % (tag, n, str(inspect.signature(o))[:44]))
    emit("api", "public classes and functions", True, " ".join(out))
except Exception as e:
    emit("api", "public classes and functions", False, "err %s" % e)

try:
    from openminion.tools.exec.plugin import ExecRunArgs, ExecRunResult
    for cls, tag in ((ExecRunArgs, "args"), (ExecRunResult, "res")):
        flds = getattr(cls, "model_fields", None) or getattr(cls, "__fields__", {})
        emit(tag, "%s field names" % cls.__name__, True, " ".join(str(k) for k in flds))
        emit(tag + "t", "%s field types" % cls.__name__, True,
             " ".join("%s:%s" % (k, getattr(v, "annotation", getattr(v, "outer_type_", "?"))) for k, v in flds.items()))
except Exception as e:
    emit("args", "ExecRunArgs/Result fields", False, "err %s" % e)

try:
    d = os.path.join(pkgdir, "tools", "exec")
    emit("files", "exec package files", True, " ".join(sorted(os.listdir(d))))
except Exception as e:
    emit("files", "exec package files", False, "err %s" % e)

print("DONE", flush=True)

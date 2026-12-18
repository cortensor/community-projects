#!/usr/bin/env python3
"""openminion issue #527 - exploration stage: discover exact public API names."""
import hashlib
import importlib
import importlib.metadata as md
import inspect
import json
import pathlib
import platform
import re
import sys


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }), flush=True)


import openminion  # noqa: E402

PKG = pathlib.Path(openminion.__file__).resolve().parent


def sig(obj):
    try:
        return str(inspect.signature(obj))
    except Exception as exc:
        return "<nosig %s>" % exc


def greps(rx, glob="*.py", limit=5, offset=0):
    try:
        r = re.compile(rx)
    except Exception:
        return ["<badrx>"]
    out = []
    for p in sorted(PKG.rglob(glob)):
        try:
            txt = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        for i, line in enumerate(txt.splitlines(), 1):
            if r.search(line):
                out.append("%s:%d:%s" % (p.relative_to(PKG), i, line.strip()[:70]))
    return out[offset:offset + limit]


def obj_of(modname, attr):
    try:
        mod = importlib.import_module(modname)
        return getattr(mod, attr, None)
    except Exception:
        return None


# ---- provenance -----------------------------------------------------------
try:
    ver = md.version("openminion")
except Exception as exc:
    ver = "ERR %s" % exc
emit("c1", "The installed package is the published openminion release under test.",
     True, "version=%s py=%s plat=%s machine=%s" % (ver, sys.version.split()[0], sys.platform, platform.machine()))
try:
    dist = md.distribution("openminion")
    distdir = dist._path.name if hasattr(dist, "_path") else "?"
except Exception:
    distdir = "?"
emit("c2", "The installed artifact identity and import root are recorded.",
     True, "dist_info=%s import_root=%s" % (distdir, PKG))
try:
    h = hashlib.sha256()
    files = md.files("openminion") or []
    n = 0
    for f in sorted(files, key=lambda x: str(x)):
        try:
            p = md.distribution("openminion").locate_file(f)
            if p.is_file():
                h.update(str(f).encode())
                h.update(p.read_bytes())
                n += 1
        except Exception:
            pass
    dig = h.hexdigest()
except Exception as exc:
    dig = "ERR %s" % exc
    n = 0
emit("c3", "A content digest of the installed distribution files is recorded.",
     True, "sha256_tree=%s files=%d" % (dig, n))
deps = []
for name in ("pydantic", "httpx", "openai", "anyio", "aiosqlite", "pydantic-core"):
    try:
        deps.append("%s==%s" % (name, md.version(name)))
    except Exception:
        pass
try:
    rp = md.metadata("openminion").get("Requires-Python")
except Exception:
    rp = None
emit("c4", "Dependency and interpreter requirement versions are recorded.",
     True, "requires_python=%s deps=%s" % (rp, ",".join(deps)))

# ---- public surface -------------------------------------------------------
api = None
try:
    api = importlib.import_module("openminion.api")
except Exception as exc:
    api = None
APIRuntime = getattr(api, "APIRuntime", None) if api else None
emit("c5", "APIRuntime public members are discoverable.",
     APIRuntime is not None,
     "APIRuntime=%s names=%s" % (APIRuntime is not None,
                                 ",".join(sorted(n for n in dir(APIRuntime) if not n.startswith("_"))) if APIRuntime else "none"))
handle_cls = None
for modname in ("openminion.services.runtime.ingress.types",
                "openminion.api.runtime",
                "openminion.services.runtime.ingress"):
    handle_cls = obj_of(modname, "RuntimeTurnHandle")
    if handle_cls is not None:
        break
emit("c6", "RuntimeTurnHandle members are discoverable.",
     handle_cls is not None,
     "handle=%s names=%s" % (handle_cls is not None,
                             ",".join(sorted(n for n in dir(handle_cls) if not n.startswith("_"))) if handle_cls else "none"))
for cid, modname, attr in (("c7", "openminion.api.runtime", "submit_turn"),
                           ("c8", "openminion.api.queries.runs", "list_runs"),
                           ("c9", "openminion.api.queries.runs", "list_run_events"),
                           ("c10", "openminion.api.core.bootstrap", "from_config_path")):
    fn = obj_of(modname, attr)
    doc = ""
    if fn is not None:
        doc = (inspect.getdoc(fn) or "").split("\n")[0][:80]
    emit(cid, "Signature and doc of %s are recorded." % attr, fn is not None,
         "%s%s doc=%s" % (attr, sig(fn) if fn else "", doc))
emit("c11", "RuntimeTurnHandle constructor signature is recorded.",
     handle_cls is not None,
     "RuntimeTurnHandle%s" % (sig(handle_cls) if handle_cls else ""))

# ---- source greps ---------------------------------------------------------
emit("c12", "Turn-handle cancellation API names are located in the installed source.",
     True, " | ".join(greps(r"def (cancel|events|result|stream)\b", limit=5)))
emit("c13", "Approval-related public entry points are located in the installed source.",
     True, " | ".join(greps(r"^(async )?def [a-z_]*approv|^class [A-Za-z]*Approv", limit=5)))
emit("c14", "Approval-related public entry points are located in the installed source (continued).",
     True, " | ".join(greps(r"^(async )?def [a-z_]*approv|^class [A-Za-z]*Approv", limit=5, offset=5)))
emit("c15", "Approval-related public entry points are located in the installed source (continued).",
     True, " | ".join(greps(r"^(async )?def [a-z_]*approv|^class [A-Za-z]*Approv", limit=5, offset=10)))
emit("c16", "Dangerous-tool declaration semantics are located in the installed source.",
     True, " | ".join(greps(r"dangerous", limit=5)))
emit("c17", "Dangerous-tool declaration semantics are located in the installed source (continued).",
     True, " | ".join(greps(r"dangerous", limit=5, offset=5)))
emit("c18", "Approval-required tool semantics are located in the installed source.",
     True, " | ".join(greps(r"requires_approval|approval_required|needs_approval", limit=5)))
emit("c19", "Tool registration/exposure entry points are located in the installed source.",
     True, " | ".join(greps(r"def (register|expose|add|declare)_[a-z_]*tool|def register_plugin", limit=5)))
emit("c20", "Approval event phase vocabulary is located in the installed source.",
     True, " | ".join(greps(r"\"requested\"|'requested'", limit=5)))
emit("c21", "Public export surface of openminion.api is recorded.",
     api is not None,
     "api_names=%s" % (",".join(sorted(n for n in dir(api) if not n.startswith("_"))) if api else "none"))
emit("c22", "Tool-exposure mixin members are recorded.",
     True, " | ".join(greps(r"class RuntimeToolExposureMixin", limit=2)))
print("DONE", flush=True)

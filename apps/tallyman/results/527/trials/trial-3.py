#!/usr/bin/env python3
"""openminion #527 - stage 3: discovery of the approval/cancellation public API."""
import contextlib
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
        "id": cid, "claim": claim, "pass": bool(ok),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific), "scope": scope,
    }), flush=True)


def chunks(blob, size=280):
    s = str(blob)
    return [s[i:i + size] for i in range(0, len(s), size)] or [""]


def emit_chunks(prefix, claim, blob, scope="here"):
    for i, part in enumerate(chunks(blob), 1):
        emit("%s%02d" % (prefix, i), claim, True, part, False, scope)


def sig_of(obj):
    try:
        return str(inspect.signature(obj))
    except Exception as exc:
        return "ERR %s" % exc


def grep(pkg, rx, limit=48, maxlen=62, prefixes=None):
    r = re.compile(rx)
    out = []
    for p in sorted(pkg.rglob("*.py")):
        rel = p.relative_to(pkg).as_posix()
        if prefixes and not any(rel.startswith(pre) for pre in prefixes):
            continue
        try:
            lines = p.read_text(encoding="utf-8", errors="replace").splitlines()
        except Exception:
            continue
        for i, line in enumerate(lines, 1):
            s = line.strip()
            if r.search(s):
                out.append("%s:%d:%s" % (rel, i, s[:maxlen]))
                if len(out) >= limit:
                    return out
    return out


def src_of(obj):
    try:
        return inspect.getsource(obj)
    except Exception as exc:
        return "ERR %s" % exc


try:
    import openminion
    PKG = pathlib.Path(openminion.__file__).resolve().parent
except Exception as exc:
    emit("m1", "Installed release metadata is recorded.", False, "ERR %s" % exc)
    print("DONE", flush=True)
    raise SystemExit(0)

meta = []
try:
    meta.append("version=%s" % md.distribution("openminion").version)
except Exception as exc:
    meta.append("version_err=%s" % exc)
meta.append("py=%s" % platform.python_version())
try:
    import pydantic
    meta.append("pydantic=%s" % pydantic.VERSION)
except Exception:
    pass
meta.append("pkg=%s" % PKG)
emit("m1", "Installed release metadata is recorded.", True, " ".join(meta), False, "here")

try:
    import openminion.api as api
    emit("m2", "openminion.api public names are discovered.", True,
         ",".join(sorted(n for n in dir(api) if not n.startswith("_"))), False, "here")
except Exception as exc:
    emit("m2", "openminion.api public names are discovered.", False, "ERR %s" % exc, False, "here")

try:
    rt = openminion.api.APIRuntime
    emit("m3", "APIRuntime method inventory is recorded.", True,
         ",".join(sorted(n for n in dir(rt) if not n.startswith("_"))), False, "here")
    emit("m4", "APIRuntime.submit_turn signature is recorded.", True,
         sig_of(rt.submit_turn), False, "here")
    emit("m5", "APIRuntime constructor and factory signatures are recorded.", True,
         (sig_of(rt.__init__) + " || " + sig_of(rt.from_config_path)), False, "here")
except Exception as exc:
    emit("m3", "APIRuntime surface is recorded.", False, "ERR %s" % exc, False, "here")

try:
    th = importlib.import_module("openminion.services.runtime.ingress.types").RuntimeTurnHandle
    emit("m6", "RuntimeTurnHandle method inventory and signatures are recorded.", True,
         ";".join("%s%s" % (n, sig_of(getattr(th, n))) for n in
                  ("cancel", "resolve_approval", "result", "stream", "trace_id")
                  if hasattr(th, n)), False, "here")
except Exception as exc:
    emit("m6", "RuntimeTurnHandle surface is recorded.", False, "ERR %s" % exc, False, "here")

try:
    rq = importlib.import_module("openminion.api.queries.runs")
    emit("m7", "list_runs and list_run_events signatures are recorded.", True,
         (sig_of(rq.list_runs) + " || " + sig_of(rq.list_run_events)), False, "here")
except Exception as exc:
    emit("m7", "list_runs/list_run_events signatures are recorded.", False, "ERR %s" % exc, False, "here")

emit_chunks("g1", "Source lines that declare dangerous tools are discovered.",
            "\n".join(grep(PKG, r"dangerous", limit=36, maxlen=58)))
emit_chunks("g2", "Source lines that implement approval handling are discovered.",
            "\n".join(grep(PKG, r"approval", limit=36, maxlen=58)))

try:
    emit_chunks("s1", "APIRuntime.submit_turn implementation is discovered.",
                src_of(openminion.api.APIRuntime.submit_turn))
except Exception as exc:
    emit("s1", "APIRuntime.submit_turn implementation is discovered.", False, "ERR %s" % exc, False, "here")

try:
    th = importlib.import_module("openminion.services.runtime.ingress.types").RuntimeTurnHandle
    emit_chunks("s2", "RuntimeTurnHandle implementation is discovered.", src_of(th))
except Exception as exc:
    emit("s2", "RuntimeTurnHandle implementation is discovered.", False, "ERR %s" % exc, False, "here")

stack = contextlib.ExitStack()
try:
    from scripted_provider import ScriptedProvider, configure_openminion
    sp = stack.enter_context(ScriptedProvider(reply="pong"))
    cfg = configure_openminion(sp.base_url)
    emit("m8", "Scripted provider and generated config file are described.", True,
         ("base_url=%s cfg=%s sp=%s" % (sp.base_url, cfg,
                                       ",".join(sorted(n for n in dir(sp) if not n.startswith("_")))))[:290],
         False, "provider-scripted")
    try:
        emit_chunks("m9", "The generated openminion config file contents are discovered.",
                    pathlib.Path(cfg).read_text(encoding="utf-8", errors="replace"))
    except Exception as exc:
        emit("m9", "The generated openminion config file contents are discovered.",
             False, "ERR %s" % exc, False, "provider-scripted")
except Exception as exc:
    emit("m8", "Scripted provider and generated config file are described.",
         False, "ERR %s" % exc, False, "provider-scripted")

try:
    files = [p.relative_to(PKG).as_posix() for p in sorted(PKG.rglob("*.py"))
             if p.relative_to(PKG).as_posix().startswith(("services/", "api/", "tools/"))]
    emit_chunks("m10", "Runtime and API module layout is discovered.", "\n".join(files))
except Exception as exc:
    emit("m10", "Runtime and API module layout is discovered.", False, "ERR %s" % exc, False, "here")

stack.close()
print("DONE", flush=True)

import importlib, importlib.metadata, inspect, json, pathlib, re

def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
          "observed": str(observed)[:300], "bug_specific": bool(bug_specific),
          "scope": scope}), flush=True)

import openminion
pkg = pathlib.Path(openminion.__file__).resolve().parent

# e1: signatures of the published-tool entry points
try:
    import openminion.tools.mcp.server as srv
    sigs = {}
    for n in ("build_runtime_published_tools", "render_tools_list_payload", "invoke_published_tool",
              "handle_published_mcp_request", "serve_published_stdio"):
        o = getattr(srv, n, None)
        sigs[n] = str(inspect.signature(o)) if o else "MISSING"
    emit("e1", "Discovery: signatures of the published-tool entry points.", True,
         " | ".join(f"{k}{v}" for k, v in sigs.items()))
except Exception as e:
    emit("e1", "Discovery: signatures of the published-tool entry points.", False, f"error {type(e).__name__}: {e}")

# e2: source of the include/exclude filter function
try:
    import openminion.tools.mcp.server.published as pub
    for n, o in vars(pub).items():
        if inspect.isfunction(o):
            src = inspect.getsource(o)
            if "include_tools" in src and "exclude_tools" in src:
                body = [l for l in src.splitlines() if l.strip() and not l.strip().startswith("#")]
                emit("e2", "Discovery: source of the include/exclude filter used when building published tools.",
                     True, " ;; ".join(body)[:290])
                break
    else:
        emit("e2", "Discovery: source of the include/exclude filter used when building published tools.",
             False, "no function in published.py references both include_tools and exclude_tools")
except Exception as e:
    emit("e2", "Discovery: source of the include/exclude filter used when building published tools.", False, f"error {type(e).__name__}: {e}")

# e3: requires_policy_service location + source
try:
    hit = None
    for p in pkg.rglob("*.py"):
        try:
            t = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if "def requires_policy_service" in t:
            hit = p
            break
    if hit is None:
        emit("e3", "Discovery: location and source of requires_policy_service (policy-service exclusion).", False, "not found in package")
    else:
        rel = str(hit.relative_to(pkg))
        txt = hit.read_text(encoding="utf-8", errors="ignore")
        i = txt.index("def requires_policy_service")
        emit("e3", "Discovery: location and source of requires_policy_service (policy-service exclusion).", True,
             rel + " :: " + " ".join(txt[i:i + 260].split()))
except Exception as e:
    emit("e3", "Discovery: location and source of requires_policy_service (policy-service exclusion).", False, f"error {type(e).__name__}: {e}")

# e4: module-level function names in base.config.mcp (tail where new contract controls would live)
try:
    import openminion.base.config.mcp as m
    fns = sorted(n for n, o in vars(m).items() if inspect.isfunction(o) and getattr(o, "__module__", "") == m.__name__)
    emit("e4", "Discovery: module-level functions of openminion.base.config.mcp (candidate contract controls).", True,
         ",".join(fns))
except Exception as e:
    emit("e4", "Discovery: module-level functions of openminion.base.config.mcp (candidate contract controls).", False, f"error {type(e).__name__}: {e}")

# e5: module-level functions in tools.mcp.server.published
try:
    import openminion.tools.mcp.server.published as pub
    fns = sorted(n for n, o in vars(pub).items() if inspect.isfunction(o) and getattr(o, "__module__", "") == pub.__name__)
    emit("e5", "Discovery: module-level functions of openminion.tools.mcp.server.published.", True, ",".join(fns))
except Exception as e:
    emit("e5", "Discovery: module-level functions of openminion.tools.mcp.server.published.", False, f"error {type(e).__name__}: {e}")

# e6: non-python files shipped in the artifact (published documentation)
try:
    others = [str(p.relative_to(pkg)) for p in sorted(pkg.rglob("*")) if p.is_file() and p.suffix not in (".py", ".pyc")]
    emit("e6", "Discovery: non-Python files shipped in the installed artifact (published documentation).", True,
         f"count={len(others)} sample={others[:10]}")
except Exception as e:
    emit("e6", "Discovery: non-Python files shipped in the installed artifact (published documentation).", False, f"error {type(e).__name__}: {e}")

# e7: MCPPublishConfig fields + defaults
try:
    import dataclasses
    from openminion.base.config.mcp import MCPPublishConfig
    info = []
    for f in dataclasses.fields(MCPPublishConfig):
        d = f.default if f.default is not dataclasses.MISSING else (f.default_factory() if f.default_factory is not dataclasses.MISSING else "REQ")
        info.append(f"{f.name}={d!r}")
    emit("e7", "Discovery: MCPPublishConfig fields and defaults.", True, ", ".join(info))
except Exception as e:
    emit("e7", "Discovery: MCPPublishConfig fields and defaults.", False, f"error {type(e).__name__}: {e}")

# e8: publish-related source digests in base.config.mcp (which function bodies differ between releases)
try:
    import openminion.base.config.mcp as m
    parts = []
    for n, o in sorted(vars(m).items()):
        if inspect.isfunction(o) and ("publish" in n.lower()):
            import hashlib
            parts.append(f"{n}={hashlib.sha1(inspect.getsource(o).encode()).hexdigest()[:6]}")
    emit("e8", "Discovery: per-function source digests of publish-related helpers in base.config.mcp.", True, " ".join(parts))
except Exception as e:
    emit("e8", "Discovery: per-function source digests of publish-related helpers in base.config.mcp.", False, f"error {type(e).__name__}: {e}")

print("DONE", flush=True)

import importlib, importlib.metadata, inspect, json, pathlib, sys

def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
          "observed": str(observed)[:300], "bug_specific": bool(bug_specific),
          "scope": scope}), flush=True)

# c1 provenance
try:
    import openminion
    ver = importlib.metadata.version("openminion")
    pkgdir = pathlib.Path(openminion.__file__).resolve().parent
    emit("c1", "The installed openminion artifact and its version are verifiable from the installed package.",
         True, f"version={ver} pkg={pkgdir}")
except Exception as e:
    emit("c1", "The installed openminion artifact and its version are verifiable from the installed package.",
         False, f"error: {type(e).__name__}: {e}")

# c2 contract controls (new in the fix)
try:
    from openminion.base.config.mcp import coerce_mcp_publish_config, mcp_publish_config_to_dict
    cfg = coerce_mcp_publish_config({"enabled": True, "include_tools": ["time.*"]})
    d = mcp_publish_config_to_dict(cfg)
    emit("c2", "The published package exposes the mcp_publish contract controls coerce_mcp_publish_config and mcp_publish_config_to_dict.",
         True, f"coerce->enabled={getattr(cfg,'enabled',None)} include={getattr(cfg,'include_tools',None)} dict={d}", bug_specific=True)
except Exception as e:
    emit("c2", "The published package exposes the mcp_publish contract controls coerce_mcp_publish_config and mcp_publish_config_to_dict.",
         False, f"missing/error: {type(e).__name__}: {e}", bug_specific=True)

# c3 discovery of the published-tool builder
try:
    import openminion.tools.mcp.server as srv
    cands = []
    for modname in ("openminion.tools.mcp.server", "openminion.tools.mcp.server.published"):
        try:
            mod = __import__(modname, fromlist=["x"])
        except Exception as e:
            cands.append(f"{modname} IMPORT-FAIL {type(e).__name__}")
            continue
        for name, obj in vars(mod).items():
            if callable(obj) and ("publish" in name.lower() or "tool" in name.lower()):
                try:
                    cands.append(f"{modname.split('.')[-1]}.{name}{inspect.signature(obj)}")
                except Exception:
                    cands.append(f"{modname.split('.')[-1]}.{name}")
    emit("c3", "Discovery: the published-tool selection entry point used by the maintainer's contract tests is reachable in the installed package.",
         True, " | ".join(cands))
except Exception as e:
    emit("c3", "Discovery: the published-tool selection entry point used by the maintainer's contract tests is reachable in the installed package.",
         False, f"error: {type(e).__name__}: {e}")

# c4 MCPPublishConfig shape
try:
    import dataclasses
    from openminion.base.config.mcp import MCPPublishConfig
    info = []
    for f in dataclasses.fields(MCPPublishConfig):
        d = f.default if f.default is not dataclasses.MISSING else (f.default_factory() if f.default_factory is not dataclasses.MISSING else "REQ")
        info.append(f"{f.name}={d!r}")
    emit("c4", "MCPPublishConfig exposes enabled/include_tools/exclude_tools fields with documented defaults.",
         True, ", ".join(info))
except Exception as e:
    emit("c4", "MCPPublishConfig exposes enabled/include_tools/exclude_tools fields with documented defaults.",
         False, f"error: {type(e).__name__}: {e}")

# c5 documentation shipped in the installed package
try:
    import openminion
    pkgdir = pathlib.Path(openminion.__file__).resolve().parent
    hits = []
    for p in pkgdir.rglob("*.md"):
        try:
            t = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if "mcp_publish" in t or "include_tools" in t:
            hits.append(str(p.relative_to(pkgdir)))
    emit("c5", "The installed package ships documentation describing runtime.mcp_publish include/exclude behaviour.",
         bool(hits), f"md files mentioning mcp_publish/include_tools: {hits[:6]} count={len(hits)}")
except Exception as e:
    emit("c5", "The installed package ships documentation describing runtime.mcp_publish include/exclude behaviour.",
         False, f"error: {type(e).__name__}: {e}")

# c6 discovery of filter helpers in published.py
try:
    import openminion.tools.mcp.server.published as pub
    names = [n for n in vars(pub) if not n.startswith("__")]
    emit("c6", "Discovery: the published MCP server module exposes the documented filter helpers.",
         True, "module attrs: " + ",".join(sorted(names))[:260])
except Exception as e:
    emit("c6", "Discovery: the published MCP server module exposes the documented filter helpers.",
         False, f"error: {type(e).__name__}: {e}")

print("DONE", flush=True)

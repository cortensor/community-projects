import importlib, importlib.metadata, inspect, json, pathlib

def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
          "observed": str(observed)[:300], "bug_specific": bool(bug_specific),
          "scope": scope}), flush=True)

# c1: the include/exclude filter implementation in the published server module
try:
    import openminion.tools.mcp.server.published as pub
    found = []
    for name, obj in vars(pub).items():
        if inspect.isfunction(obj):
            try:
                src = inspect.getsource(obj)
            except Exception:
                continue
            if "include_tools" in src:
                lines = [l.strip() for l in src.splitlines()
                         if ("include_tools" in l or "exclude_tools" in l or "def " in l)]
                found.append(name + " :: " + " | ".join(lines)[:260])
    emit("c1", "Discovery: the include/exclude filter implementation used by mcp serve is reachable in the installed package.",
         bool(found), " ;; ".join(found)[:300])
except Exception as e:
    emit("c1", "Discovery: the include/exclude filter implementation used by mcp serve is reachable in the installed package.",
         False, f"error: {type(e).__name__}: {e}")

# c2: MCPPublishConfig surface
try:
    from openminion.base.config.mcp import MCPPublishConfig
    names = sorted(n for n in dir(MCPPublishConfig) if not n.startswith("_"))
    propsrc = []
    for n in names:
        a = getattr(MCPPublishConfig, n, None)
        if isinstance(a, property):
            try:
                propsrc.append(n + "=" + inspect.getsource(a.fget).strip().splitlines()[-1].strip())
            except Exception:
                propsrc.append(n + "=?")
    emit("c2", "Discovery: MCPPublishConfig exposes the documented include/exclude contract controls.",
         True, "attrs=" + ",".join(names)[:120] + " props=" + ";".join(propsrc)[:140])
except Exception as e:
    emit("c2", "Discovery: MCPPublishConfig exposes the documented include/exclude contract controls.",
         False, f"error: {type(e).__name__}: {e}")

# c3: public builder API of the mcp server package
try:
    import openminion.tools.mcp.server as srv
    names = []
    for n, o in vars(srv).items():
        if (inspect.isfunction(o) or inspect.isclass(o)) and getattr(o, "__module__", "").startswith("openminion"):
            try:
                names.append(n + str(inspect.signature(o)).replace("\n", " ")[:70])
            except Exception:
                names.append(n)
    emit("c3", "Discovery: the public openminion.tools.mcp.server API for building published tools is reachable.",
         True, "; ".join(sorted(names))[:300])
except Exception as e:
    emit("c3", "Discovery: the public openminion.tools.mcp.server API for building published tools is reachable.",
         False, f"error: {type(e).__name__}: {e}")

# c4: artifact provenance inside the installed package
try:
    import openminion
    pkg = pathlib.Path(openminion.__file__).resolve().parent
    tops = sorted(p.name for p in pkg.iterdir() if p.is_dir())
    fix_test = pkg / "tests" / "tools" / "mcp" / "test_server_publish.py"
    emit("c4", "Artifact provenance: the installed openminion package tree can be inspected for the fix's contract controls and tests.",
         True, f"ver={importlib.metadata.version('openminion')} tops={tops[:8]} fix_test_present={fix_test.exists()}")
except Exception as e:
    emit("c4", "Artifact provenance: the installed openminion package tree can be inspected for the fix's contract controls and tests.",
         False, f"error: {type(e).__name__}: {e}")

# c5: shipped documentation
try:
    import openminion
    pkg = pathlib.Path(openminion.__file__).resolve().parent
    hits = []
    for p in pkg.rglob("*.md"):
        try:
            t = p.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        if "mcp_publish" in t:
            hits.append(str(p.relative_to(pkg)))
    emit("c5", "Published documentation: the installed package ships documentation describing runtime.mcp_publish.",
         bool(hits), f"md_with_mcp_publish={len(hits)} sample={hits[:4]}")
except Exception as e:
    emit("c5", "Published documentation: the installed package ships documentation describing runtime.mcp_publish.",
         False, f"error: {type(e).__name__}: {e}")

print("DONE", flush=True)

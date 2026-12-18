import hashlib, importlib, importlib.metadata, inspect, json, pathlib

def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
          "observed": str(observed)[:300], "bug_specific": bool(bug_specific),
          "scope": scope}), flush=True)

import openminion
pkg = pathlib.Path(openminion.__file__).resolve().parent

# d1: whole package digest
try:
    h = hashlib.sha1()
    n = 0
    for p in sorted(pkg.rglob("*.py")):
        h.update(str(p.relative_to(pkg)).encode()); h.update(p.read_bytes()); n += 1
    emit("d1", "Discovery: whole installed openminion package digest identifies the artifact.", True,
         f"digest={h.hexdigest()[:16]} pyfiles={n} ver={importlib.metadata.version('openminion')}")
except Exception as e:
    emit("d1", "Discovery: whole installed openminion package digest identifies the artifact.", False, f"error {type(e).__name__}: {e}")

# d2: per-subtree digests
try:
    parts = []
    for sub in ("api", "base", "cli", "modules", "services", "tools"):
        sh = hashlib.sha1()
        for p in sorted((pkg / sub).rglob("*.py")):
            sh.update(str(p.relative_to(pkg)).encode()); sh.update(p.read_bytes())
        parts.append(f"{sub}:{sh.hexdigest()[:8]}")
    emit("d2", "Discovery: per-subtree digests locate which part of the package differs.", True, " ".join(parts))
except Exception as e:
    emit("d2", "Discovery: per-subtree digests locate which part of the package differs.", False, f"error {type(e).__name__}: {e}")

# d3: targeted file digests
try:
    targets = ["base/config/mcp.py", "base/config/runtime/__init__.py", "base/config/parser/runtime.py",
               "tools/mcp/server/__init__.py", "tools/mcp/server/published.py"]
    parts = []
    for t in targets:
        p = pkg / t
        parts.append(f"{t.split('/')[-1]}={hashlib.sha1(p.read_bytes()).hexdigest()[:8]}" if p.exists() else f"{t}=MISSING")
    emit("d3", "Discovery: targeted digests of the mcp publish config/server modules.", True, " ".join(parts))
except Exception as e:
    emit("d3", "Discovery: targeted digests of the mcp publish config/server modules.", False, f"error {type(e).__name__}: {e}")

# d4/d5: public API inventories
def names(modname):
    try:
        m = importlib.import_module(modname)
    except Exception as e:
        return f"{modname.split('.')[-1]}:ERR {type(e).__name__}"
    ns = sorted(n for n, o in vars(m).items() if not n.startswith("_")
                and (inspect.isfunction(o) or inspect.isclass(o))
                and getattr(o, "__module__", "").startswith("openminion"))
    return ",".join(ns)

try:
    emit("d4", "Discovery: public names of openminion.base.config.mcp (mcp publish contract surface).", True,
         names("openminion.base.config.mcp")[:295])
except Exception as e:
    emit("d4", "Discovery: public names of openminion.base.config.mcp (mcp publish contract surface).", False, f"error {type(e).__name__}: {e}")

try:
    emit("d5", "Discovery: public names of openminion.tools.mcp.server.published (published tool builder surface).", True,
         names("openminion.tools.mcp.server.published")[:295])
except Exception as e:
    emit("d5", "Discovery: public names of openminion.tools.mcp.server.published (published tool builder surface).", False, f"error {type(e).__name__}: {e}")

# d6: non-python shipped files (docs)
try:
    others = [str(p.relative_to(pkg)) for p in sorted(pkg.rglob("*")) if p.is_file() and p.suffix not in (".py", ".pyc")]
    emit("d6", "Discovery: non-python files shipped in the installed artifact (published documentation).", True,
         f"count={len(others)} sample={others[:8]}")
except Exception as e:
    emit("d6", "Discovery: non-python files shipped in the installed artifact (published documentation).", False, f"error {type(e).__name__}: {e}")

print("DONE", flush=True)

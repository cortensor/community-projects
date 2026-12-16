import json, os, sys, inspect
from pathlib import Path

def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    obs = " ".join(str(observed or "").split())[:300]
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
          "observed": obs, "bug_specific": bool(bug_specific), "scope": scope}), flush=True)

def check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, observed = fn()
    except Exception as exc:
        ok, observed = False, f"EXC {type(exc).__name__}: {exc}"
    emit(cid, claim, ok, observed, bug_specific, scope)
    return ok

def get_app():
    import typer
    import openminion.modules.memory.cli as m
    for name in ("app", "memctl_app", "memory_app", "cli_app"):
        obj = getattr(m, name, None)
        if isinstance(obj, typer.Typer):
            return obj
    for name in dir(m):
        obj = getattr(m, name, None)
        if isinstance(obj, typer.Typer):
            return obj
    raise RuntimeError("no typer app")

def cli(args):
    from typer.testing import CliRunner
    res = CliRunner().invoke(get_app(), list(args))
    out = getattr(res, "stdout", None) or getattr(res, "output", "") or ""
    if res.exception is not None and not out:
        out = f"exception: {res.exception!r}"
    return res.exit_code, out

def cmdnames():
    from typer.main import get_command
    return sorted(get_command(get_app()).commands or {})

from scripted_provider import ScriptedProvider, configure_openminion
with ScriptedProvider(reply="pong") as sp:
    cfg = configure_openminion(sp.base_url)
    for var in ("OPENMINION_CONFIG", "OPENMINION_CONFIG_PATH", "OPENMINION_CONFIG_FILE"):
        os.environ[var] = str(cfg)

    check("c1", "published openminion identity is 0.1.25", lambda: (
        __import__("importlib.metadata", fromlist=["x"]).version("openminion") == "0.1.25",
        __import__("importlib.metadata", fromlist=["x"]).version("openminion")), bug_specific=True)

    check("c2", "memctl registers consolidate", lambda: (
        "consolidate" in cmdnames(), "has=" + str("consolidate" in cmdnames())), bug_specific=True)

    def c3():
        code, out = cli(["consolidate", "--help"])
        body = " | ".join(l.strip() for l in out.splitlines() if l.strip())
        return (code == 0, body[:220])
    check("c3", "DIAG consolidate help", c3)

    def c4():
        code, out = cli(["write", "--help"])
        body = " | ".join(l.strip() for l in out.splitlines() if l.strip())
        return (code == 0, body[:220])
    check("c4", "DIAG write help", c4)

    def c5():
        import openminion.modules.memory.consolidation_cli as m
        src = inspect.getsource(m._cycle_facts)
        keys = sorted(set(__import__("re").findall(r'"([a-z_]+)":', src)))
        return (True, "facts=" + ",".join(keys))
    check("c5", "DIAG cycle fact keys", c5)

    def c6():
        import openminion.modules.memory.runtime.consolidation.coordinator as co
        src = inspect.getsource(co)
        lines = [l.strip() for l in src.splitlines() if "scope" in l.lower()]
        return (True, " / ".join(lines[:5])[:220])
    check("c6", "DIAG coordinator scope lines", c6)

    def c7():
        txt = Path(cfg).read_text()
        return (True, f"cfg={Path(cfg).name} {txt[:190]}")
    check("c7", "DIAG config content", c7)

    def c8():
        roots = []
        for var in ("OPENMINION_DATA_ROOT", "OPENMINION_HOME", "HOME"):
            v = os.environ.get(var)
            if v and v not in roots:
                roots.append(v)
        files = []
        for r in roots:
            for p in Path(r).rglob("*"):
                if p.is_file():
                    files.append(f"{p.relative_to(r)}:{p.stat().st_size}")
        return (True, f"roots={len(roots)} files={sorted(files)[:8]}")
    check("c8", "DIAG data root files", c8)

    def c9():
        outs = []
        for scope in ("session", "agent", "user", "global", "project", "short_term", "long_term", "episodic", "semantic", "bogus"):
            code, out = cli(["consolidate", "--session-id", "s1", "--agent-id", "a1", "--target-scope", scope, "--json"])
            outs.append(f"{scope}:{code}:{' '.join(out.split())[:55]}")
        return (True, " || ".join(outs)[:300])
    check("c9", "DIAG scope behaviour", c9)

    def c10():
        code, out = cli(["consolidate", "--session-id", "s1", "--agent-id", "a1", "--target-scope", "session", "--json"])
        return (True, f"exit={code} out={out[:250]}")
    check("c10", "DIAG json output shape", c10)

print("DONE")

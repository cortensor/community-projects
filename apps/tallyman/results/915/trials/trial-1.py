import json, os, sys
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

_APP = None
def get_app():
    global _APP
    if _APP is None:
        import typer
        import openminion.modules.memory.cli as m
        cand = None
        for name in ("app", "memctl_app", "memory_app", "cli_app", "main_app"):
            obj = getattr(m, name, None)
            if isinstance(obj, typer.Typer):
                cand = obj
                break
        if cand is None:
            for name in dir(m):
                obj = getattr(m, name, None)
                if isinstance(obj, typer.Typer):
                    cand = obj
                    break
        if cand is None:
            for name in dir(m):
                if "app" not in name.lower():
                    continue
                obj = getattr(m, name, None)
                if callable(obj):
                    try:
                        out = obj()
                    except Exception:
                        continue
                    if isinstance(out, typer.Typer):
                        cand = out
                        break
        if cand is None:
            raise RuntimeError("memctl Typer app not found in openminion.modules.memory.cli")
        _APP = cand
    return _APP

def cli(args):
    from typer.testing import CliRunner
    app = get_app()
    res = CliRunner().invoke(app, list(args))
    out = ""
    for attr in ("output", "stdout"):
        v = getattr(res, attr, None)
        if v:
            out += str(v)
    if not out:
        try:
            out = str(res.stderr)
        except Exception:
            out = ""
    if res.exception is not None and not out:
        out = f"exception: {res.exception!r}"
    return res.exit_code, out

def cmd_names():
    from typer.main import get_command
    cmd = get_command(get_app())
    return sorted(getattr(cmd, "commands", {}) or {})

def version():
    try:
        import importlib.metadata as md
        return md.version("openminion")
    except Exception:
        import openminion
        return getattr(openminion, "__version__", "unknown")

from scripted_provider import ScriptedProvider, configure_openminion

with ScriptedProvider(reply="pong") as sp:
    try:
        cfg = configure_openminion(sp.base_url)
    except TypeError:
        cfg = configure_openminion(base_url=sp.base_url)
    for var in ("OPENMINION_CONFIG", "OPENMINION_CONFIG_PATH", "OPENMINION_CONFIG_FILE"):
        os.environ[var] = str(cfg)

    check("c1", "published openminion release identity is 0.1.25 (the release that first contains the fix)",
          lambda: (version() == "0.1.25", f"version={version()}"), bug_specific=True)

    def c2():
        import openminion.modules.memory.consolidation_cli as mod
        return (hasattr(mod, "register_consolidate_command"),
                f"module={mod.__name__} register={hasattr(mod, 'register_consolidate_command')} "
                f"MANUAL_TURN_ID={getattr(mod, 'MANUAL_TURN_ID', None)}")
    check("c2", "published package ships the manual consolidate command module with register_consolidate_command",
          c2, bug_specific=True)

    def c3():
        names = cmd_names()
        return ("consolidate" in names, f"commands={names}")
    check("c3", "the memctl app registers a 'consolidate' command", c3, bug_specific=True)

    def c4():
        code, out = cli(["consolidate", "--help"])
        needed = ["--session-id", "--agent-id", "--target-scope", "--turn-id", "--model", "--force", "--json"]
        missing = [o for o in needed if o not in out]
        return (code == 0 and not missing, f"exit={code} missing={missing} out={out[:200]}")
    check("c4", "memctl consolidate --help exposes --session-id/--agent-id/--target-scope/--turn-id/--model/--force/--json",
          c4, bug_specific=True)

    def c5():
        code, out = cli(["consolidate"])
        ok = code != 0 and ("Missing option" in out or "--session-id" in out) and "No such command" not in out
        return (ok, f"exit={code} out={out[:220]}")
    check("c5", "memctl consolidate refuses to run without the required --session-id/--agent-id/--target-scope",
          c5, bug_specific=True)

    def c6():
        code, out = cli(["--help"])
        return ("consolidate" in out, f"exit={code} out={out[:220]}")
    check("c6", "memctl --help lists the consolidate command", c6, bug_specific=True)

    def c7():
        code, out = cli(["consolidate", "--session-id", "s1", "--agent-id", "a1", "--target-scope", "bogus-scope", "--json"])
        return (True, f"exit={code} out={out[:280]}")
    check("c7", "DIAG unsupported target scope behaviour", c7)

    def c8():
        outs = []
        for scope in ("session", "agent", "user", "global", "short_term", "long_term", "memory", "local"):
            code, out = cli(["consolidate", "--session-id", "s1", "--agent-id", "a1", "--target-scope", scope, "--json"])
            outs.append(f"{scope}:{code}:{' '.join(out.split())[:90]}")
            if "scope" not in out.lower():
                break
        return (True, " || ".join(outs)[:280])
    check("c8", "DIAG valid scope discovery", c8)

    def c9():
        code, out = cli(["write", "--help"])
        return (True, f"exit={code} out={out[:280]}")
    check("c9", "DIAG memctl write --help", c9)

    def c10():
        try:
            txt = Path(cfg).read_text()
        except Exception as exc:
            txt = f"ERR {exc}"
        return (True, f"cfg={cfg} text={txt[:240]}")
    check("c10", "DIAG config file written by configure_openminion", c10)

    def c11():
        roots = []
        for var in ("OPENMINION_DATA_ROOT", "OPENMINION_HOME", "HOME"):
            v = os.environ.get(var)
            if v and v not in roots:
                roots.append(v)
        seen = []
        for r in roots:
            for p in Path(r).rglob("*"):
                if p.is_file():
                    try:
                        seen.append(f"{p.relative_to(r)}:{p.stat().st_size}")
                    except Exception:
                        seen.append(str(p))
        return (True, f"roots={roots} files={sorted(seen)[:12]}")
    check("c11", "DIAG files created under data/home roots", c11)

    def c12():
        models = [str((b or {}).get("model")) for b in (sp.requests or [])]
        return (True, f"requests={len(sp.requests or [])} models={models[:6]}")
    check("c12", "DIAG scripted provider request log", c12)

print("DONE")

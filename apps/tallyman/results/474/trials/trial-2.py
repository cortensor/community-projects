#!/usr/bin/env python3
"""Discovery probe: learn the installed openminion public tool-execution surface."""
from __future__ import annotations

import inspect
import json
import subprocess
import sys
from importlib import metadata


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok),
        "observed": str(observed)[:300], "bug_specific": bool(bug_specific),
        "scope": scope,
    }), flush=True)


def safe(fn, default="ERR"):
    try:
        return fn()
    except BaseException as exc:
        return f"{default}: {type(exc).__name__}: {exc}"


def main():
    import openminion

    emit("c1", "installed openminion version and import path",
         True, f"openminion=={metadata.version('openminion')} at {openminion.__file__}")

    # --- what is `tool`? ---------------------------------------------------
    t = getattr(openminion, "tool", None)
    emit("d1", "DISCOVERY: type/signature of openminion.tool",
         True, safe(lambda: f"type={type(t).__name__} sig={inspect.signature(t)}"))
    emit("d2", "DISCOVERY: full openminion public export list",
         True, safe(lambda: ",".join(sorted(n for n in dir(openminion) if not n.startswith("_")))))

    # --- registration strategies ------------------------------------------
    def add(a: int, b: int, /) -> int:
        return a + b

    def probe():
        out = []
        strategies = [
            ("tool(fn)", lambda: t(add)),
            ("tool()(fn)", lambda: t()(add)),
            ("tool(name='x')(fn)", lambda: t(name="x")(add)),
            ("tool(add, name='x')", lambda: t(add, name="x")),
            ("tool(description='d')(fn)", lambda: t(description="d")(add)),
        ]
        for label, fn in strategies:
            try:
                res = fn()
            except BaseException as exc:
                out.append(f"{label}->{type(exc).__name__}: {exc}")
                continue
            attrs = ",".join(sorted(n for n in dir(res) if not n.startswith("_")))[:90]
            out.append(f"{label}->{type(res).__name__}[{attrs}]")
        return " || ".join(out)

    emit("d3", "DISCOVERY: which @tool registration call shapes work",
         True, safe(probe))

    # --- what does a registered decl look like? ---------------------------
    def decl_probe():
        res = t(add)
        d = getattr(res, "tool_decl", None)
        if d is None:
            return f"no tool_decl; obj attrs={','.join(sorted(dir(res)))[:150]}"
        return (f"tool_decl type={type(d).__name__} attrs="
                f"{','.join(sorted(n for n in dir(d) if not n.startswith('_')))[:180]}")
    emit("d4", "DISCOVERY: attributes of a registered tool / tool_decl",
         True, safe(decl_probe))

    # --- candidate executor modules ---------------------------------------
    mods = ["openminion.modules.tool.framework", "openminion.modules.tool.exposure",
            "openminion.api.operations.tools", "openminion.api.runtime",
            "openminion.modules.tool.registry", "openminion.modules.tool"]
    for i, m in enumerate(mods):
        def show(m=m):
            mod = __import__(m, fromlist=["*"])
            names = [n for n in sorted(dir(mod)) if not n.startswith("_")]
            fns = []
            for n in names:
                obj = getattr(mod, n)
                if inspect.isfunction(obj):
                    try:
                        fns.append(f"{n}{inspect.signature(obj)}")
                    except Exception:
                        fns.append(n)
            return f"names={names} funcs={fns}"
        emit(f"d5_{i}", f"DISCOVERY: contents of {m}",
             True, safe(show))

    # --- Agent surface ------------------------------------------------------
    def agent_probe():
        A = getattr(openminion, "Agent", None)
        if A is None:
            return "no Agent"
        return (f"init={inspect.signature(A.__init__)} methods="
                f"{[n for n in sorted(dir(A)) if not n.startswith('_')]}")
    emit("d6", "DISCOVERY: openminion.Agent signature and methods",
         True, safe(agent_probe))

    # --- APIRuntime surface --------------------------------------------------
    def rt_probe():
        from openminion.api import APIRuntime
        return (f"init={inspect.signature(APIRuntime.__init__)} "
                f"methods={[n for n in sorted(dir(APIRuntime)) if not n.startswith('_')]}")
    emit("d7", "DISCOVERY: openminion.api.APIRuntime signature and methods",
         True, safe(rt_probe))

    # --- CLI surface ---------------------------------------------------------
    def cli_probe():
        out = subprocess.run([sys.executable, "-m", "openminion", "--help"],
                             capture_output=True, text=True, timeout=120)
        txt = (out.stdout or "") + (out.stderr or "")
        return f"rc={out.returncode} " + " ".join(txt.split())[:230]
    emit("d8", "DISCOVERY: CLI `python -m openminion --help` output",
         True, safe(cli_probe))

    def cli_sub():
        out = subprocess.run([sys.executable, "-m", "openminion", "--help"],
                             capture_output=True, text=True, timeout=120)
        txt = out.stdout or ""
        import re
        subs = sorted(set(re.findall(r"\{([a-z0-9,\-_]+)\}", txt)))
        return "subcommand-groups=" + " ".join(subs)[:230]
    emit("d9", "DISCOVERY: CLI subcommand groups",
         True, safe(cli_sub))

    print("DONE", flush=True)


if __name__ == "__main__":
    try:
        main()
    except BaseException as exc:
        import traceback
        traceback.print_exc()
        print("DONE", flush=True)

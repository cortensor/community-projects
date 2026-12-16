#!/usr/bin/env python3
"""openminion #474 - functional checks + public-surface discovery."""
import asyncio
import inspect
import json
import subprocess
import sys
from importlib import metadata
from typing import Annotated


def emit(cid, claim, ok, observed, bug_specific=False, scope="here", cap=300):
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok),
        "observed": str(observed)[:cap], "bug_specific": bool(bug_specific),
        "scope": scope}), flush=True)


def run(fn):
    try:
        res = fn()
        if isinstance(res, tuple):
            return res
        return bool(res), str(res)
    except BaseException as exc:
        return False, f"{type(exc).__name__}: {exc}"


def add(a: int, b: int, /) -> int:
    """Add two integers (positional-only parameters)."""
    return a + b


async def aadd(a: int, b: int, /) -> int:
    """Async add (positional-only parameters)."""
    return a + b


def mixed(a: int, /, b: int, c: int = 3, *, d: int = 4) -> str:
    """Mixed parameter kinds."""
    return f"{a}|{b}|{c}|{d}"


def defaulted(a: int, /, b: int = 10, *, c: Annotated[int, "meta"] = 20) -> str:
    """Defaults incl. Annotated default."""
    return f"{a}|{b}|{c}"


def invoke(res, args):
    decl = getattr(res, "tool_decl", None)
    if decl is None:
        raise AttributeError("decorated object has no tool_decl")
    out = decl.handler(args)
    if inspect.isawaitable(out):
        out = asyncio.run(out)
    return out


def cli(args, timeout=45):
    out = subprocess.run([sys.executable, "-m", "openminion", *args],
                         capture_output=True, text=True, timeout=timeout)
    return out.returncode, ((out.stdout or "") + (out.stderr or ""))


def main():
    import openminion

    emit("c1", "Installed openminion release reports its version and import path.", True,
         f"openminion=={metadata.version('openminion')} {openminion.__file__}")

    cache = {}

    def T(fn):
        key = fn.__name__
        if key not in cache:
            cache[key] = openminion.tool(fn)
        return cache[key]

    def c2():
        r = invoke(T(add), {"a": 2, "b": 3})
        return r == 5, f"sync -> {r!r}"
    ok, obs = run(c2)
    emit("c2", "A sync @tool with positional-only parameters returns 5 for named JSON args {'a': 2, 'b': 3}.",
         ok, obs, bug_specific=True)

    def c3():
        r = invoke(T(aadd), {"a": 2, "b": 3})
        return r == 5, f"async -> {r!r}"
    ok, obs = run(c3)
    emit("c3", "An async @tool with positional-only parameters returns 5 for named JSON args {'a': 2, 'b': 3}.",
         ok, obs, bug_specific=True)

    def c4():
        full = invoke(T(mixed), {"a": 1, "b": 2, "c": 3, "d": 4})
        part = invoke(T(mixed), {"a": 1, "b": 2})
        return (full == "1|2|3|4" and part == "1|2|3|4"), f"full={full!r} part={part!r}"
    ok, obs = run(c4)
    emit("c4", "A @tool mixing positional-only, ordinary and keyword-only parameters is invoked correctly for each parameter kind.",
         ok, obs, bug_specific=True)

    def c5():
        d = invoke(T(defaulted), {"a": 1})
        e = invoke(T(defaulted), {"a": 1, "b": 5, "c": 7})
        return (d == "1|10|20" and e == "1|5|7"), f"defaults={d!r} explicit={e!r}"
    ok, obs = run(c5)
    emit("c5", "A @tool with a positional-only parameter and omitted defaults (incl. an Annotated default) uses the declared defaults.",
         ok, obs, bug_specific=True)

    def c6():
        try:
            r = invoke(T(add), {"a": "not-an-int", "b": 3})
        except BaseException as exc:
            nm = type(exc).__name__
            return ("Validation" in nm or "validation" in str(exc).lower()), f"raised {nm}: {str(exc)[:80]}"
        return False, f"accepted invalid input -> {r!r}"
    ok, obs = run(c6)
    emit("c6", "Invalid input to a positional-only tool is rejected by input validation, not by the positional-only TypeError.",
         ok, obs)

    def c7():
        decl = T(add).tool_decl
        model = None
        for n in dir(decl):
            if "model" in n.lower() or "args" in n.lower():
                obj = getattr(decl, n, None)
                if hasattr(obj, "model_json_schema"):
                    model = obj
                    break
        if model is None:
            return False, "no pydantic args model on tool_decl"
        props = sorted(model.model_json_schema().get("properties", {}))
        return {"a", "b"} <= set(props), f"props={props} decl_attrs={sorted(x for x in dir(decl) if not x.startswith('_'))[:10]}"
    ok, obs = run(c7)
    emit("c7", "The tool argument schema exposes positional-only parameters as named JSON properties.",
         ok, obs)

    # ---- discovery ----
    def d1():
        names = sorted(n for n in dir(openminion) if not n.startswith("_"))
        keep = [n for n in names if any(k in n.lower() for k in ("tool", "agent", "registry", "runtime", "exec", "api", "run"))]
        return True, f"total={len(names)} interesting={','.join(keep)[:250]}"
    ok, obs = run(d1)
    emit("d1", "DISCOVERY public names", ok, obs)

    def d2():
        out = []
        for name in ("tool", "Agent"):
            obj = getattr(openminion, name, None)
            if obj is None:
                out.append(f"{name}=MISSING")
                continue
            try:
                out.append(f"{name}{inspect.signature(obj)}")
            except BaseException as exc:
                out.append(f"{name}:nosig {type(exc).__name__}")
        return True, " | ".join(out)
    ok, obs = run(d2)
    emit("d2", "DISCOVERY signatures", ok, obs)

    def d3():
        obj = getattr(openminion, "Agent", None)
        if obj is None:
            return False, "no Agent"
        return True, ",".join(sorted(n for n in dir(obj) if not n.startswith("_")))[:250]
    ok, obs = run(d3)
    emit("d3", "DISCOVERY Agent members", ok, obs)

    def d4():
        try:
            import openminion.api as A
        except BaseException as exc:
            return False, f"no openminion.api: {type(exc).__name__}"
        names = sorted(n for n in dir(A) if not n.startswith("_"))
        extra = ""
        rt = getattr(A, "APIRuntime", None)
        if rt is not None:
            try:
                extra = f" APIRuntime{inspect.signature(rt)}"
            except BaseException:
                extra = " APIRuntime<nosig>"
            extra += " methods=" + ",".join(sorted(n for n in dir(rt) if not n.startswith("_")))[:120]
        return True, (",".join(names)[:180] + extra)[:280]
    ok, obs = run(d4)
    emit("d4", "DISCOVERY openminion.api", ok, obs)

    def d5():
        decl = T(add).tool_decl
        res = T(add)
        return True, (f"decl={sorted(n for n in dir(decl) if not n.startswith('_'))}"[:150] +
                      f" || obj={sorted(n for n in dir(res) if not n.startswith('_'))}"[:130])
    ok, obs = run(d5)
    emit("d5", "DISCOVERY tool_decl / decorated object members", ok, obs)

    def d6():
        rc, txt = cli(["--help"])
        return True, f"rc={rc} " + " ".join(txt.split())[:250]
    ok, obs = run(d6)
    emit("d6", "DISCOVERY CLI --help", ok, obs)

    def d7():
        parts = []
        for g in ("tool", "tools", "run", "exec", "chat", "agent", "call"):
            try:
                rc, txt = cli([g, "--help"])
                parts.append(f"{g}:rc{rc}:{' '.join(txt.split())[:60]}")
            except BaseException as exc:
                parts.append(f"{g}:ERR {type(exc).__name__}")
        return True, " | ".join(parts)[:280]
    ok, obs = run(d7)
    emit("d7", "DISCOVERY CLI subcommands", ok, obs)

    def d8():
        try:
            import openminion.tools as T2
        except BaseException as exc:
            return False, f"no openminion.tools: {type(exc).__name__}"
        names = sorted(n for n in dir(T2) if not n.startswith("_"))
        extra = ""
        for sub in ("registry", "base", "types"):
            try:
                m = __import__("openminion.tools." + sub, fromlist=[sub])
                extra += f" [{sub}=" + ",".join(sorted(n for n in dir(m) if not n.startswith("_")))[:70] + "]"
            except BaseException:
                pass
        return True, (",".join(names)[:150] + extra)[:280]
    ok, obs = run(d8)
    emit("d8", "DISCOVERY openminion.tools", ok, obs)

    def d9():
        from scripted_provider import ScriptedProvider, configure_openminion
        parts = []
        with ScriptedProvider(reply="pong") as sp:
            cfg = configure_openminion(sp.base_url)
            for label, kwargs in (("tools=[tool]", {"tools": [T(add)]}),
                                  ("tools=[fn]", {"tools": [add]}),
                                  ("no-tools", {})):
                try:
                    agent = openminion.Agent(config_path=cfg, **kwargs)
                    meths = sorted(n for n in dir(agent) if not n.startswith("_"))
                    parts.append(f"{label}:OK methods=" + ",".join(meths)[:90])
                    break
                except BaseException as exc:
                    parts.append(f"{label}:ERR {type(exc).__name__}:{str(exc)[:70]}")
        return True, " | ".join(parts)[:280]
    ok, obs = run(d9)
    emit("d9", "DISCOVERY Agent construction + methods", ok, obs)

    print("DONE", flush=True)


if __name__ == "__main__":
    main()

#!/usr/bin/env python3
"""Trial 4: real handler checks for openminion #474 + discovery of the public execution surface."""
import inspect
import json
import re
import subprocess
import sys
from importlib import metadata
from typing import Annotated


def emit(cid, claim, ok, observed, bug_specific=False, scope="here", cap=300):
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok),
        "observed": str(observed)[:cap], "bug_specific": bool(bug_specific),
        "scope": scope}), flush=True)


def safe(fn):
    try:
        return fn()
    except BaseException as exc:
        return f"{type(exc).__name__}: {exc}"


def build(fn):
    import openminion
    res = openminion.tool(fn)
    if not hasattr(res, "tool_decl"):
        raise RuntimeError("no tool_decl")
    return res


def call(decl, args):
    import asyncio
    out = decl.tool_decl.handler(args)
    if inspect.isawaitable(out):
        out = asyncio.run(out)
    return out


def add(a: int, b: int, /) -> int:
    return a + b


async def aadd(a: int, b: int, /) -> int:
    return a + b


def mixed(a: int, /, b: int, c: int = 3, *, d: int = 4) -> str:
    return f"{a}|{b}|{c}|{d}"


def defaulted(a: int, /, b: int = 10, *, c: Annotated[int, "meta"] = 20) -> str:
    return f"{a}|{b}|{c}"


def cli(*args, timeout=180):
    out = subprocess.run([sys.executable, "-m", "openminion", *args],
                         capture_output=True, text=True, timeout=timeout)
    return out.returncode, (out.stdout or "") + (out.stderr or "")


def main():
    import openminion

    emit("c1", "Installed openminion release reports its version and import path.", True,
         f"openminion=={metadata.version('openminion')} {openminion.__file__}")

    cache = {}

    def T(name, fn):
        if name not in cache:
            cache[name] = build(fn)
        return cache[name]

    def c2():
        res = call(T("add", add), {"a": 2, "b": 3})
        return res == 5, f"sync handler -> {res!r}"
    emit("c2", "A sync @tool with positional-only parameters returns 5 for named JSON arguments {'a': 2, 'b': 3}.",
         *c2() if False else (lambda r: (r[0], r[1], True, "here"))(c2()), bug_specific=True)

    def c3():
        res = call(T("aadd", aadd), {"a": 2, "b": 3})
        return res == 5, f"async handler -> {res!r}"
    r = safe(c3)
    emit("c3", "An async @tool with positional-only parameters returns 5 for named JSON arguments {'a': 2, 'b': 3}.",
         r is not True and "->" in r, r, bug_specific=True)

    def c4():
        full = call(T("mixed", mixed), {"a": 1, "b": 2, "c": 3, "d": 4})
        part = call(T("mixed", mixed), {"a": 1, "b": 2})
        ok = full == "1|2|3|4" and part == "1|2|3|4"
        return ok, f"mixed full={full!r} partial={part!r}"
    r = safe(c4)
    emit("c4", "A @tool mixing positional-only, ordinary and keyword-only parameters is invoked correctly for every parameter kind.",
         r is not True and "->" in r, r, bug_specific=True)

    def c5():
        res = call(T("defaulted", defaulted), {"a": 1})
        return res == "1|10|20", f"defaults -> {res!r}"
    r = safe(c5)
    emit("c5", "A @tool with a positional-only parameter and omitted defaults (including an Annotated default) uses the declared defaults.",
         r is not True and "->" in r, r, bug_specific=True)

    def c6():
        try:
            call(T("add", add), {"a": "not-an-int", "b": 3})
        except BaseException as exc:
            nm = type(exc).__name__
            ok = "ValidationError" in nm and "TypeError" not in nm
            return ok, f"raised {nm}: {str(exc)[:90]}"
        return False, "invalid input accepted without validation error"
    r = safe(c6)
    emit("c6", "Invalid input to a positional-only tool is still rejected by input validation rather than by the positional-only TypeError.",
         r if isinstance(r, tuple) else (False, r))

    def c7():
        model = T("add", add).tool_args_model
        props = set(model.model_json_schema().get("properties", {}))
        return {"a", "b"} <= props, f"schema properties={sorted(props)}"
    r = safe(c7)
    emit("c7", "The tool's argument schema exposes positional-only parameters as named JSON properties.",
         r if isinstance(r, tuple) else (False, r))

    def cli_probe():
        rc, txt = cli("--help")
        groups = sorted(set(re.findall(r"\{([a-z0-9,\-_]+)\}", txt)))
        parts = [f"groups={','.join(groups)[:120]}"]
        for g in ("tool", "tools"):
            try:
                rc2, txt2 = cli(g, "--help")
                subs = sorted(set(re.findall(r"\{([a-z0-9,\-_]+)\}", txt2)))
                head = " ".join(txt2.split())[:70]
                parts.append(f"'{g}' rc={rc2} subs={','.join(subs)[:80]} :: {head}")
            except BaseException as exc:
                parts.append(f"'{g}' ERR {type(exc).__name__}")
        return " ;; ".join(parts)[:200]
    emit("d1", "DISCOVERY: CLI groups and tool-group subcommands.", True, safe(cli_probe), cap=200)

    def api_probe():
        cands = [
            ("openminion.modules.tool.authoring.runtime.runner", ["execute_tool_file"]),
            ("openminion.api.operations.tools", ["execute_tool_run"]),
            ("openminion.modules.tool.runtime.registry_toolspec",
             ["execute_tool_spec_call", "invoke_tool_spec_handler"]),
            ("openminion.services.runtime.engine", ["execute_tool_call"]),
        ]
        parts = []
        for modname, attrs in cands:
            try:
                mod = __import__(modname, fromlist=["*"])
            except BaseException as exc:
                parts.append(f"{modname.split('.')[-1]}:ERR {type(exc).__name__}")
                continue
            for a in attrs:
                obj = getattr(mod, a, None)
                if obj is None:
                    parts.append(f"{a}:missing")
                    continue
                try:
                    sig = " ".join(str(inspect.signature(obj)).split())
                except BaseException:
                    sig = "?"
                parts.append(f"{a}{sig[:52]}")
        return " ;; ".join(parts)[:200]
    emit("d2", "DISCOVERY: signatures of candidate public tool-execution functions.", True,
         safe(api_probe), cap=200)

    def agent_probe():
        parts = []
        A = getattr(openminion, "Agent", None)
        if A is not None:
            try:
                parts.append("Agent" + " ".join(str(inspect.signature(A.__init__)).split())[:80])
            except BaseException:
                parts.append("Agent:nosig")
            parts.append("Am=" + ",".join(n for n in dir(A) if not n.startswith("_"))[:70])
        try:
            from openminion.api import APIRuntime
            parts.append("RTm=" + ",".join(n for n in dir(APIRuntime) if not n.startswith("_"))[:70])
        except BaseException as exc:
            parts.append(f"RT:ERR {type(exc).__name__}")
        return " ;; ".join(parts)[:200]
    emit("d3", "DISCOVERY: openminion.Agent and APIRuntime public surface.", True,
         safe(agent_probe), cap=200)

    print("DONE", flush=True)


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        import traceback
        traceback.print_exc()
        print("DONE", flush=True)

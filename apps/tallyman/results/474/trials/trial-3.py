#!/usr/bin/env python3
"""Discovery probe #2: diagnose fixtures individually and hunt for the public tool executor."""
from __future__ import annotations

import importlib
import inspect
import json
import pkgutil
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


ARGS_LIKE = {"args", "arguments", "input", "inputs", "payload", "params",
             "raw_args", "tool_args", "arguments_json", "tool_arguments", "tool_input"}
NAME_LIKE = {"tool_name", "name", "tool", "tool_id", "tool_key"}


def build(fn):
    import openminion
    res = openminion.tool(fn)
    if not hasattr(res, "tool_decl"):
        raise RuntimeError(f"no tool_decl: attrs={dir(res)}")
    return res


def handler_call(decl, args):
    import asyncio
    out = decl.tool_decl.handler(args)
    if inspect.isawaitable(out):
        out = asyncio.run(out)
    return out


def main():
    import openminion

    emit("c1", "installed openminion version and import path", True,
         f"openminion=={metadata.version('openminion')} at {openminion.__file__}")

    # ---------- per-fixture diagnostics ---------------------------------
    def mk_add(a: int, b: int, /) -> int:
        return a + b

    async def mk_aadd(a: int, b: int, /) -> int:
        return a + b

    def mk_mixed(a: int, /, b: int, c: int = 3, *, d: int = 4) -> str:
        return f"{a}|{b}|{c}|{d}"

    def mk_defaulted(a: int, /, b: int = 10, *, c: int = 20) -> str:
        return f"{a}|{b}|{c}"

    from typing import Annotated

    def mk_annotated(a: int, /, b: int = 10, *, c: Annotated[int, "meta"] = 20) -> str:
        return f"{a}|{b}|{c}"

    fixtures = [("add", mk_add), ("aadd", mk_aadd), ("mixed", mk_mixed),
                ("defaulted", mk_defaulted), ("annotated", mk_annotated)]
    built = {}
    for i, (name, fn) in enumerate(fixtures):
        def probe(fn=fn, name=name):
            decl = build(fn)
            built[name] = decl
            return (f"built ok; tool_decl attrs="
                    f"{','.join(sorted(n for n in dir(decl.tool_decl) if not n.startswith('_')))[:110]}")
        emit(f"f{i}", f"DISCOVERY: fixture {name} registers via openminion.tool",
             True, safe(probe))

    # handler behaviour on whatever built
    for i, (name, _fn) in enumerate(fixtures):
        def probe(name=name):
            if name not in built:
                return f"not built: {safe(lambda: build(dict(fixtures)[name]))}"
            decl = built[name]
            args = {"a": 2, "b": 3}
            if name == "mixed":
                args = {"a": 1, "b": 2, "c": 3, "d": 4}
            elif name in ("defaulted", "annotated"):
                args = {"a": 1}
            out = handler_call(decl, args)
            return f"handler({args}) -> {out!r}"
        emit(f"h{i}", f"DISCOVERY: handler result for fixture {name}", True, safe(probe))

    # ---------- schema shape ---------------------------------------------
    def schema_probe():
        decl = built.get("add")
        if decl is None:
            return "no add fixture"
        model = getattr(decl, "tool_args_model", None)
        if model is None:
            return "no tool_args_model"
        return "model_fields=" + str(sorted(model.model_fields)) + " schema=" + json.dumps(
            model.model_json_schema().get("properties", {}))[:150]
    emit("d1", "DISCOVERY: tool_args_model fields and JSON schema", True, safe(schema_probe))

    def decl_probe():
        decl = built.get("add")
        if decl is None:
            return "no add fixture"
        d = decl.tool_decl
        return (f"name={getattr(d, 'name', None)!r} attrs="
                f"{','.join(sorted(n for n in dir(d) if not n.startswith('_')))[:120]}")
    emit("d2", "DISCOVERY: tool_decl name and attributes", True, safe(decl_probe))

    # ---------- scan for public tool executors ---------------------------
    import openminion as _om
    root = _om.__path__
    found = {}
    scanned = 0
    for mod_info in pkgutil.walk_packages(root, prefix="openminion."):
        name = mod_info.name
        if not (name.startswith("openminion.modules.tool") or name.startswith("openminion.api")):
            continue
        if any(s in name for s in ("agent", "browser", "k8s", "cloud", "github", "gitops",
                                   "blockchain", "commerce", "gws", "iac", "memory")):
            continue
        try:
            mod = importlib.import_module(name)
        except BaseException:
            continue
        scanned += 1
        for attr in dir(mod):
            if attr.startswith("_"):
                continue
            try:
                obj = getattr(mod, attr)
            except BaseException:
                continue
            if not inspect.isfunction(obj):
                continue
            try:
                sig = inspect.signature(obj)
            except (TypeError, ValueError):
                continue
            pnames = [p.lower() for p in sig.parameters]
            has_args = any(p in ARGS_LIKE for p in pnames)
            has_name = any(p in NAME_LIKE for p in pnames)
            interesting = (has_args and has_name) or (
                "tool" in attr.lower() and any(k in attr.lower() for k in
                                               ("exec", "call", "run", "invoke", "dispatch", "perform")))
            if interesting:
                found[f"{name}.{attr}"] = f"{attr}{sig}"

    emit("d3", f"DISCOVERY: candidate tool executor functions (scanned {scanned} modules)",
         True, " ;; ".join(f"{k}{v}" for k, v in list(found.items())[:9])[:290])

    # ---------- Agent / APIRuntime ---------------------------------------
    def agent_probe():
        A = getattr(openminion, "Agent", None)
        if A is None:
            return "no Agent"
        return f"init={inspect.signature(A.__init__)} methods={[n for n in sorted(dir(A)) if not n.startswith('_')]}"
    emit("d4", "DISCOVERY: openminion.Agent signature and methods", True, safe(agent_probe))

    def rt_probe():
        from openminion.api import APIRuntime
        return f"init={inspect.signature(APIRuntime.__init__)} methods={[n for n in sorted(dir(APIRuntime)) if not n.startswith('_')]}"
    emit("d5", "DISCOVERY: openminion.api.APIRuntime signature and methods", True, safe(rt_probe))

    def api_mods():
        import openminion.api as A
        return "api exports=" + ",".join(sorted(n for n in dir(A) if not n.startswith("_")))
    emit("d6", "DISCOVERY: openminion.api exports", True, safe(api_mods))

    def tools_mod():
        import openminion.tools as T
        return "tools exports=" + ",".join(sorted(n for n in dir(T) if not n.startswith("_")))
    emit("d7", "DISCOVERY: openminion.tools exports", True, safe(tools_mod))

    # ---------- CLI ------------------------------------------------------
    def cli_help():
        out = subprocess.run([sys.executable, "-m", "openminion", "--help"],
                             capture_output=True, text=True, timeout=120)
        txt = (out.stdout or "") + (out.stderr or "")
        return f"rc={out.returncode} " + " ".join(txt.split())[:240]
    emit("d8", "DISCOVERY: CLI `python -m openminion --help`", True, safe(cli_help))

    def cli_subs():
        import re
        out = subprocess.run([sys.executable, "-m", "openminion", "--help"],
                             capture_output=True, text=True, timeout=120)
        subs = sorted(set(re.findall(r"\{([a-z0-9,\-_]+)\}", out.stdout or "")))
        return "groups=" + " ".join(subs)[:240]
    emit("d9", "DISCOVERY: CLI subcommand groups", True, safe(cli_subs))

    print("DONE", flush=True)


if __name__ == "__main__":
    try:
        main()
    except BaseException:
        import traceback
        traceback.print_exc()
        print("DONE", flush=True)

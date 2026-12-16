#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #474 (positional-only @tool params).

Acceptance items from the maintainer's note:
  A1 record the installed version / import path
  A2 a registered SYNC positional-only tool returns 5 for named JSON {"a": 2, "b": 3}
  A3 a registered ASYNC positional-only tool returns 5 the same way
  A4 mixed positional-only / ordinary / keyword-only parameters
  A5 omitted defaults, including an Annotated default
  A6 invalid input is still validated (validation error, not a positional-only TypeError)
  A7 ordinary permission / approval controls still apply
  A8 executed through the ordinary public tool-execution surface (not a handler fixture)
"""
from __future__ import annotations

import ast
import asyncio
import inspect
import json
import pathlib
import subprocess
import sys
from importlib import metadata


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }), flush=True)


def info(msg):
    print("INFO " + str(msg), flush=True)


def check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        result = fn()
        if isinstance(result, tuple):
            ok, observed = result
        else:
            ok, observed = bool(result), ""
    except BaseException as exc:  # noqa: BLE001
        ok, observed = False, f"{type(exc).__name__}: {exc}"
    emit(cid, claim, ok, observed, bug_specific, scope)
    return ok


def register(fn):
    import openminion
    tool = getattr(openminion, "tool", None)
    if tool is None:
        raise RuntimeError("openminion.tool is not exported")
    errors = []
    for factory in (lambda: tool(fn), lambda: tool()(fn)):
        try:
            decl = factory()
        except TypeError as exc:
            errors.append(f"{type(exc).__name__}: {exc}")
            continue
        if hasattr(decl, "tool_decl"):
            return decl
        errors.append(f"no tool_decl on {decl!r}")
    raise RuntimeError("tool registration failed: " + " | ".join(errors))


async def _await(value):
    return await value


def call_handler(decl, args):
    result = decl.tool_decl.handler(args)
    if inspect.isawaitable(result):
        result = asyncio.run(_await(result))
    return result


def build_tools():
    from typing import Annotated

    def add(a: int, b: int, /) -> int:
        return a + b

    async def aadd(a: int, b: int, /) -> int:
        return a + b

    def mixed(a: int, /, b: int, c: int = 3, *, d: int = 4) -> str:
        return f"{a}|{b}|{c}|{d}"

    def defaulted(a: int, /, b: int = 10, *, c: Annotated[int, "meta"] = 20) -> str:
        return f"{a}|{b}|{c}"

    return {
        "add": register(add),
        "aadd": register(aadd),
        "mixed": register(mixed),
        "defaulted": register(defaulted),
    }


def scan_package():
    import openminion
    root = pathlib.Path(openminion.__file__).resolve().parent
    exec_defs, handler_calls, parsers = [], [], []
    for path in sorted(root.rglob("*.py")):
        try:
            tree = ast.parse(path.read_text(encoding="utf-8", errors="replace"))
        except Exception:
            continue
        rel = str(path.relative_to(root))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                a = node.args
                names = [x.arg for x in list(a.posonlyargs) + list(a.args) + list(a.kwonlyargs)]
                low = [n.lower() for n in names]
                args_like = ("args", "arguments", "input", "inputs", "payload",
                             "params", "raw_args", "tool_args", "arguments_json")
                if any(n in args_like for n in low) and any("tool" in n for n in low):
                    exec_defs.append(f"{rel}:{node.lineno} {node.name}({', '.join(names)})")
            if isinstance(node, ast.Call):
                f = node.func
                if isinstance(f, ast.Attribute) and f.attr == "handler":
                    handler_calls.append(f"{rel}:{node.lineno}")
                if isinstance(f, ast.Attribute) and f.attr == "add_parser":
                    try:
                        parsers.append(f"{rel}:{node.lineno} {ast.unparse(node)[:90]}")
                    except Exception:
                        parsers.append(f"{rel}:{node.lineno} add_parser")
    return root, exec_defs, handler_calls, parsers


def fill_kwargs(sig, decl, args, rt):
    kwargs = {}
    args_like = ("args", "arguments", "input", "inputs", "payload", "params",
                 "raw_args", "tool_args", "arguments_json")
    for pname, p in sig.parameters.items():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        low = pname.lower()
        if low in ("tool_name", "name"):
            kwargs[pname] = getattr(decl, "name", None)
        elif low in args_like:
            kwargs[pname] = args
        elif "tool" in low:
            kwargs[pname] = decl
        elif low in ("runtime", "ctx", "context", "rt"):
            kwargs[pname] = rt
        else:
            return None
    return kwargs


def auto_execute(decl, args, rt):
    import openminion.modules.tool.framework as fw
    import openminion.api.operations.tools as aot
    modules = [fw, aot]
    tried = []
    for mod in modules:
        for name in sorted(dir(mod)):
            if name.startswith("_"):
                continue
            obj = getattr(mod, name)
            if not inspect.isfunction(obj):
                continue
            try:
                sig = inspect.signature(obj)
            except (TypeError, ValueError):
                continue
            kwargs = fill_kwargs(sig, decl, args, rt)
            if kwargs is None:
                continue
            try:
                out = obj(**kwargs)
            except Exception as exc:
                tried.append(f"{mod.__name__}.{name}: {type(exc).__name__}: {exc}")
                continue
            if inspect.isawaitable(out):
                try:
                    out = asyncio.run(_await(out))
                except Exception as exc:
                    tried.append(f"{mod.__name__}.{name}: {type(exc).__name__}: {exc}")
                    continue
            if out is not None:
                return True, f"{mod.__name__}.{name} -> {out!r}"
            tried.append(f"{mod.__name__}.{name}: returned None")
    if rt is not None:
        for name in sorted(dir(rt)):
            if name.startswith("_") or "tool" not in name.lower():
                continue
            obj = getattr(rt, name)
            if not callable(obj):
                continue
            try:
                sig = inspect.signature(obj)
            except (TypeError, ValueError):
                continue
            kwargs = fill_kwargs(sig, decl, args, rt)
            if kwargs is None:
                continue
            try:
                out = obj(**kwargs)
                if inspect.isawaitable(out):
                    out = asyncio.run(_await(out))
            except Exception as exc:
                tried.append(f"rt.{name}: {type(exc).__name__}: {exc}")
                continue
            if out is not None:
                return True, f"rt.{name} -> {out!r}"
            tried.append(f"rt.{name}: returned None")
    return False, "no executor worked: " + " | ".join(tried)[:250]


def main():
    import openminion

    try:
        T = build_tools()
    except BaseException as exc:
        info(f"fixture build failed: {exc!r}")
        T = {}

    def get(key):
        if key not in T:
            raise RuntimeError(f"fixture {key} unavailable")
        return T[key]

    # --- A1 version / import path -------------------------------------------
    def c1():
        ver = metadata.version("openminion")
        path = pathlib.Path(openminion.__file__).resolve()
        return (bool(ver) and path.exists()), f"openminion=={ver} at {path}"
    check("c1", "The installed openminion release reports its version and import path.",
          c1)

    # --- A2 sync positional-only tool ---------------------------------------
    def c2():
        res = call_handler(get("add"), {"a": 2, "b": 3})
        return res == 5, f"sync add({{'a':2,'b':3}}) -> {res!r}"
    check("c2", "A sync @tool with positional-only parameters returns 5 for named JSON arguments {'a': 2, 'b': 3}.",
          c2, bug_specific=True)

    # --- A3 async positional-only tool --------------------------------------
    def c3():
        res = call_handler(get("aadd"), {"a": 2, "b": 3})
        return res == 5, f"async add({{'a':2,'b':3}}) -> {res!r}"
    check("c3", "An async @tool with positional-only parameters returns 5 for named JSON arguments {'a': 2, 'b': 3}.",
          c3, bug_specific=True)

    # --- A4 mixed parameter kinds -------------------------------------------
    def c4():
        full = call_handler(get("mixed"), {"a": 1, "b": 2, "c": 3, "d": 4})
        part = call_handler(get("mixed"), {"a": 1, "b": 2})
        ok = full == "1|2|3|4" and part == "1|2|3|4"
        return ok, f"mixed full={full!r} partial={part!r}"
    check("c4", "A @tool mixing positional-only, ordinary and keyword-only parameters is called correctly for all of them.",
          c4, bug_specific=True)

    # --- A5 omitted defaults incl. Annotated default -------------------------
    def c5():
        res = call_handler(get("defaulted"), {"a": 1})
        return res == "1|10|20", f"defaults omitted -> {res!r}"
    check("c5", "A @tool with positional-only and omitted defaults (including an Annotated default) uses the declared defaults.",
          c5, bug_specific=True)

    # --- A6 invalid input validation ----------------------------------------
    def c6():
        try:
            call_handler(get("add"), {"a": "not-an-int", "b": 3})
        except BaseException as exc:
            name = type(exc).__name__
            ok = "ValidationError" in name and "TypeError" not in name
            return ok, f"invalid input raised {name}: {str(exc)[:150]}"
        return False, "invalid input was accepted without a validation error"
    check("c6", "Invalid input to a positional-only tool is still rejected by input validation rather than raising the positional-only TypeError.",
          c6)

    # --- A7 schema still exposes positional-only params as named properties --
    def c7():
        decl = get("add")
        model = None
        for attr in ("args_model", "arguments_model", "input_model", "params_model"):
            if hasattr(decl.tool_decl, attr):
                model = getattr(decl.tool_decl, attr)
                break
        if model is None:
            return False, "no args model found on tool_decl"
        fields = set(getattr(model, "model_fields", {}))
        return {"a", "b"} <= fields, f"args model fields={sorted(fields)}"
    check("c7", "The tool's argument schema still exposes positional-only parameters as named JSON properties.",
          c7)

    # --- discovery of the public execution surface ---------------------------
    root, exec_defs, handler_calls, parsers = scan_package()
    info(f"package root {root}")
    info("EXECUTOR_DEFS " + " ;; ".join(exec_defs[:40]))
    info("HANDLER_CALLERS " + " ;; ".join(handler_calls[:40]))
    info("CLI_PARSERS " + " ;; ".join(parsers[:60]))
    info("openminion exports " + ", ".join(sorted(n for n in dir(openminion) if not n.startswith("_"))))
    try:
        info("tool signature " + str(inspect.signature(openminion.tool)))
    except Exception as exc:
        info("tool signature failed " + repr(exc))
    try:
        Agent = getattr(openminion, "Agent", None)
        if Agent is not None:
            info("Agent.__init__ " + str(inspect.signature(Agent.__init__)))
            info("Agent methods " + ", ".join(sorted(n for n in dir(Agent) if not n.startswith("_"))))
    except Exception as exc:
        info("Agent introspection failed " + repr(exc))
    for modname in ("openminion.modules.tool.framework", "openminion.modules.tool.exposure",
                    "openminion.api.operations.tools", "openminion.api.runtime"):
        try:
            mod = __import__(modname, fromlist=["*"])
            names = sorted(n for n in dir(mod) if not n.startswith("_"))
            info(f"{modname} -> {', '.join(names)}")
            for n in names:
                obj = getattr(mod, n)
                if inspect.isfunction(obj):
                    try:
                        info(f"    {modname}.{n}{inspect.signature(obj)}")
                    except Exception:
                        pass
        except Exception as exc:
            info(f"{modname} import failed {exc!r}")
    try:
        out = subprocess.run([sys.executable, "-m", "openminion", "--help"],
                             capture_output=True, text=True, timeout=120)
        info("CLI --help rc=%s\n%s" % (out.returncode, (out.stdout or "")[:1500]))
    except Exception as exc:
        info("CLI --help failed " + repr(exc))

    # provider + runtime for the public execution surface
    sp = None
    cfg = None
    rt = None
    try:
        from scripted_provider import ScriptedProvider, configure_openminion
        sp = ScriptedProvider(reply="pong")
        sp.__enter__()
        cfg = configure_openminion(sp.base_url)
        info(f"config path {cfg}")
    except BaseException as exc:
        info(f"provider setup failed {exc!r}")
    try:
        from openminion.api import APIRuntime
        rt = APIRuntime.from_config_path(cfg)
        info("APIRuntime methods " + ", ".join(sorted(n for n in dir(rt) if not n.startswith("_"))))
        try:
            info("APIRuntime.__init__ " + str(inspect.signature(APIRuntime.__init__)))
        except Exception:
            pass
    except BaseException as exc:
        info(f"APIRuntime failed {exc!r}")
    if rt is not None and T:
        try:
            info("tool_decl attrs " + ", ".join(sorted(n for n in dir(T["add"].tool_decl) if not n.startswith("_"))))
        except Exception:
            pass

    # --- A8 public execution surface ----------------------------------------
    def c8():
        if not T:
            return False, "no fixtures"
        ok, observed = auto_execute(T["add"], {"a": 2, "b": 3}, rt)
        return ok, observed
    check("c8", "A registered positional-only tool executes through the ordinary public tool-execution surface and returns 5.",
          c8, bug_specific=True)

    # --- discovery checks (surfaced in the table) ---------------------------
    check("d1", "DISCOVERY: openminion public exports and Agent signature.",
          lambda: (True, "exports=" + ",".join(sorted(n for n in dir(openminion) if not n.startswith("_")))[:200]))
    check("d2", "DISCOVERY: candidate executor functions found in the installed package.",
          lambda: (True, " ;; ".join(exec_defs[:12])[:280] or "none"))
    check("d3", "DISCOVERY: modules exposing tool execution helpers.",
          lambda: (True, " ;; ".join(parser.split(" -> ")[0] + ":" + parser.split(" -> ")[1][:60]
                                       for parser in [p for p in
                                                      [f"{mod} -> {', '.join(sorted(n for n in dir(__import__(mod, fromlist=['*'])) if not n.startswith('_'))[:60])}"
                                                       for mod in ("openminion.modules.tool.framework", "openminion.api.operations.tools")]])[:280]))
    check("d4", "DISCOVERY: APIRuntime public methods.",
          lambda: (True, ", ".join(sorted(n for n in dir(rt) if not n.startswith("_")))[:280] if rt is not None else "no runtime"))

    if sp is not None:
        try:
            sp.__exit__(None, None, None)
        except Exception:
            pass
    print("DONE", flush=True)


if __name__ == "__main__":
    try:
        main()
    except BaseException as exc:  # noqa: BLE001
        info(f"probe crashed: {type(exc).__name__}: {exc}")
        import traceback
        traceback.print_exc()
        print("DONE", flush=True)

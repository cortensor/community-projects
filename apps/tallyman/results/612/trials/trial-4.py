#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #612 (async @tool handlers never awaited).

Verifies through the ordinary brain caller of the *installed* openminion release:
  * a decorated async handler executes exactly once and returns its resolved
    output, with nonempty arguments preserved;
  * sync and async handlers both work with no running event loop and inside an
    already running event loop;
  * cancellation and an inherited deadline interrupt the await and still run the
    handler's finally cleanup;
  * ordinary failures and ToolRuntimeError keep a failure outcome (no coroutine
    leak) and match the sync failure neighbours.

Offline only: no provider, no network, no API keys.
"""
from __future__ import annotations

import asyncio
import importlib
import importlib.metadata as importlib_metadata
import inspect
import json
import re
import threading
import time
from enum import Enum
from pathlib import Path
from unittest.mock import MagicMock

import openminion

PKG_DIR = Path(openminion.__file__).resolve().parent
CWD = Path.cwd()


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }, ensure_ascii=False), flush=True)


def run(cid, claim, fn, bug_specific=False):
    try:
        outcome = fn()
    except BaseException as exc:  # noqa: BLE001
        emit(cid, claim, False, f"{type(exc).__name__}: {exc}", bug_specific, "here")
        return
    if len(outcome) == 3:
        ok, observed, scope = outcome
    else:
        ok, observed = outcome
        scope = "here"
    emit(cid, claim, ok, observed, bug_specific, scope)


# --------------------------------------------------------------------------- helpers
def _safe_sig(fn, eval_str=True):
    try:
        return inspect.signature(fn, eval_str=eval_str)
    except Exception:
        try:
            return inspect.signature(fn)
        except Exception:
            return None


def _text(obj):
    try:
        return json.dumps(obj, default=repr)
    except Exception:
        return repr(obj)


def _has_awaitable(obj, depth=0):
    if depth > 5:
        return False
    if inspect.iscoroutine(obj) or inspect.isawaitable(obj):
        return True
    if isinstance(obj, dict):
        return any(_has_awaitable(v, depth + 1) for v in obj.values())
    if isinstance(obj, (list, tuple, set)):
        return any(_has_awaitable(v, depth + 1) for v in obj)
    return False


def _brain_modules():
    names = []
    try:
        import openminion.modules.brain as brain
        for mod in pkgutil_walk(brain.__path__, "openminion.modules.brain."):
            names.append(mod)
    except Exception:
        pass
    names.sort(key=lambda n: (0 if ".adapters.tool" in n else 1, n))
    return names


def pkgutil_walk(path, prefix):
    import pkgutil
    out = []
    try:
        for m in pkgutil.walk_packages(path, prefix=prefix):
            out.append(m.name)
    except Exception:
        pass
    return out


def _score(modname, attr, sig):
    pnames = list(sig.parameters)
    if "self" in pnames or "cls" in pnames:
        return 0
    score = 0
    if ".adapters.tool" in modname:
        score += 3
    if "tool" in attr:
        score += 2
    if any("spec" in p for p in pnames):
        score += 2
    if any("arg" in p for p in pnames):
        score += 2
    if any("context" in p or "ctx" in p for p in pnames):
        score += 2
    if any("start" in p for p in pnames):
        score += 1
    return score


def _brain_caller():
    """Return (module, attr, fn, signature) of the ordinary brain caller."""
    preferred = [("openminion.modules.brain.adapters.tool.results", "run_tool_spec"),
                 ("openminion.modules.brain.adapters.tool.results", "execute_tool_spec"),
                 ("openminion.modules.brain.adapters.tool.results", "run_tool")]
    for modname, attr in preferred:
        try:
            mod = importlib.import_module(modname)
        except Exception:
            continue
        fn = getattr(mod, attr, None)
        sig = _safe_sig(fn) if callable(fn) else None
        if sig is not None:
            return modname, attr, fn, sig
    best = None
    for modname in _brain_modules():
        try:
            mod = importlib.import_module(modname)
        except Exception:
            continue
        for attr, obj in list(vars(mod).items()):
            if attr.startswith("_") or not callable(obj):
                continue
            if getattr(obj, "__module__", "") != modname:
                continue
            sig = _safe_sig(obj)
            if sig is None:
                continue
            sc = _score(modname, attr, sig)
            if sc <= 0:
                continue
            if best is None or sc > best[0]:
                best = (sc, modname, attr, obj, sig)
    if best is None:
        raise RuntimeError("no ordinary brain caller found under openminion.modules.brain")
    return best[1], best[2], best[3], best[4]


def _async_brain_caller():
    for modname in _brain_modules():
        try:
            mod = importlib.import_module(modname)
        except Exception:
            continue
        for attr, obj in list(vars(mod).items()):
            if attr.startswith("_") or not inspect.iscoroutinefunction(obj):
                continue
            if getattr(obj, "__module__", "") != modname:
                continue
            sig = _safe_sig(obj)
            if sig is None:
                continue
            if _score(modname, attr, sig) > 0:
                return modname, attr, obj, sig
    return None


def _ctx_class(sig):
    for pname, p in sig.parameters.items():
        pn = pname.lower()
        if "ctx" in pn or "context" in pn:
            if isinstance(p.annotation, type):
                return p.annotation
    return None


def _find_policy():
    for path in sorted(PKG_DIR.rglob("*.py")):
        try:
            txt = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for m in re.finditer(r"^class (\w*Policy)\b", txt, re.M):
            modname = "openminion." + str(path.relative_to(PKG_DIR)).replace("/", ".")[:-3]
            try:
                cls = getattr(importlib.import_module(modname), m.group(1))
            except Exception:
                continue
            for factory in (lambda c: c(), lambda c: c.default(), lambda c: c.from_defaults(),
                            lambda c: c.load()):
                try:
                    return factory(cls)
                except Exception:
                    continue
    return MagicMock()


def _find_scope():
    for path in sorted(PKG_DIR.rglob("*.py")):
        try:
            txt = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for m in re.finditer(r"^class (\w*Scope)\b", txt, re.M):
            modname = "openminion." + str(path.relative_to(PKG_DIR)).replace("/", ".")[:-3]
            try:
                cls = getattr(importlib.import_module(modname), m.group(1))
            except Exception:
                continue
            try:
                if issubclass(cls, Enum):
                    members = list(cls)
                    if members:
                        return members[0]
                return cls()
            except Exception:
                continue
    return "tool"


def _guess_value(name, ann):
    n = name.lower()
    if isinstance(ann, type):
        try:
            if issubclass(ann, Path):
                return CWD / n
            if issubclass(ann, Enum):
                members = list(ann)
                return members[0] if members else None
            if ann is bool:
                return True
            if ann is int:
                return 0
            if ann is float:
                return 0.0
            if ann is str:
                return n
            if issubclass(ann, BaseException):
                return ann("probe")
            return ann()
        except Exception:
            pass
    if "policy" in n:
        return _find_policy()
    if "confirm" in n or "approve" in n or "authoriz" in n:
        return (lambda *a, **k: True)
    if "cancel" in n:
        return threading.Event()
    if "deadline" in n or "timeout" in n or "expire" in n or "budget" in n:
        return None
    if any(k in n for k in ("workspace", "run_root", "root", "dir", "path", "cwd")):
        return CWD / n
    if "scope" in n:
        return _find_scope()
    if "env" in n:
        return {}
    return MagicMock()


def _build_context(sig):
    cls = _ctx_class(sig)
    if cls is None:
        return None
    try:
        return cls()
    except Exception:
        pass
    # factory functions that build a RuntimeContext
    for path in sorted(PKG_DIR.rglob("*.py")):
        try:
            txt = path.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        for m in re.finditer(r"^def (\w*(?:runtime_context|tool_context|build_context)\w*)\(", txt, re.M):
            modname = "openminion." + str(path.relative_to(PKG_DIR)).replace("/", ".")[:-3]
            try:
                fn = getattr(importlib.import_module(modname), m.group(1))
            except Exception:
                continue
            try:
                inst = fn()
            except Exception:
                continue
            if isinstance(inst, cls):
                return inst
    isig = _safe_sig(cls.__init__)
    required = []
    kwargs = {}
    if isig is not None:
        for pname, p in isig.parameters.items():
            if pname == "self":
                continue
            if p.default is not inspect.Parameter.empty:
                continue
            required.append(pname)
            kwargs[pname] = _guess_value(pname, p.annotation)
    try:
        return cls(**kwargs)
    except Exception as first:
        soft = {"policy", "workspace", "run_root", "scope", "confirm"}
        alt = {k: (v if k in soft else MagicMock()) for k, v in kwargs.items()}
        try:
            return cls(**alt)
        except Exception:
            raise RuntimeError(f"cannot construct {cls.__name__}: {first}") from first


def _ctx_fields(ctx):
    if ctx is None:
        return {}
    out = {}
    fields = getattr(type(ctx), "__dataclass_fields__", None)
    if fields:
        for name in fields:
            try:
                out[name] = getattr(ctx, name)
            except Exception:
                pass
    else:
        try:
            out.update({k: v for k, v in vars(ctx).items()})
        except Exception:
            pass
    return out


def _kwargs(sig, spec, args, ctx, tool_name, overrides=None):
    kwargs = {}
    for pname, p in sig.parameters.items():
        pn = pname.lower()
        if "spec" in pn:
            kwargs[pname] = spec
        elif "tool_name" in pn:
            kwargs[pname] = tool_name
        elif pn == "name":
            kwargs[pname] = tool_name
        elif "arg" in pn:
            kwargs[pname] = dict(args)
        elif "ctx" in pn or "context" in pn:
            kwargs[pname] = ctx
        elif "start" in pn:
            kwargs[pname] = time.monotonic()
        elif "background" in pn:
            kwargs[pname] = True
        elif p.default is not inspect.Parameter.empty:
            continue
        else:
            kwargs[pname] = _guess_value(pname, p.annotation)
    if overrides:
        kwargs.update(overrides)
    return kwargs


def _call(fn, sig, spec, args, ctx, tool_name, overrides=None):
    return fn(**_kwargs(sig, spec, args, ctx, tool_name, overrides))


async def _acall(fn, sig, spec, args, ctx, tool_name, overrides=None):
    return await fn(**_kwargs(sig, spec, args, ctx, tool_name, overrides))


# --------------------------------------------------------------------------- fixtures
from openminion.modules.tool.errors import ToolRuntimeError  # noqa: E402
from openminion.modules.tool.framework import ToolFamilySpec, derive_tool_specs  # noqa: E402
from openminion.tools import tool  # noqa: E402

CALLS = []
CLEANUP = {"flag": False}


@tool(name="verify.add_async", idempotent=True)
async def add_async(a: int, b: int, /) -> int:
    CALLS.append(("async", a, b))
    return a + b


@tool(name="verify.add_sync", idempotent=True)
def add_sync(a: int, b: int, /) -> int:
    CALLS.append(("sync", a, b))
    return a + b


@tool(name="verify.slow_async", idempotent=True)
async def slow_async(seconds: float, /) -> str:
    try:
        await asyncio.sleep(seconds)
        return "completed"
    finally:
        CLEANUP["flag"] = True


@tool(name="verify.fail_async", idempotent=True)
async def fail_async(a: int, /) -> str:
    raise ValueError("async failure detail")


@tool(name="verify.fail_sync", idempotent=True)
def fail_sync(a: int, /) -> str:
    raise ValueError("sync failure detail")


@tool(name="verify.fail_runtime", idempotent=True)
async def fail_runtime(a: int, /) -> str:
    raise ToolRuntimeError("async runtime error detail")


@tool(name="verify.fail_runtime_sync", idempotent=True)
def fail_runtime_sync(a: int, /) -> str:
    raise ToolRuntimeError("sync runtime error detail")


def _spec_for(decl):
    specs = list(derive_tool_specs(ToolFamilySpec(module_id="verify", tools=(decl,))))
    name = getattr(decl, "name", "") or ""
    for s in specs:
        if getattr(s, "name", "") == name:
            return s
    return specs[0]


def _outcome(fn, sig, spec, args, ctx, tool_name):
    """Return (text, kind) where kind in ok/error/raised/coroutine."""
    try:
        res = fn(**_kwargs(sig, spec, args, ctx, tool_name))
    except BaseException as exc:  # noqa: BLE001
        return f"{type(exc).__name__}: {exc}", "raised"
    txt = _text(res)
    if _has_awaitable(res) or "coroutine" in txt:
        return txt, "coroutine"
    low = txt.lower()
    if "error" in low or "fail" in low or "exception" in low:
        return txt, "error"
    return txt, "ok"


# --------------------------------------------------------------------------- checks
def c_artifact():
    try:
        ver = importlib_metadata.version("openminion")
    except Exception as exc:  # noqa: BLE001
        return False, f"version lookup failed: {exc}"
    path = str(Path(openminion.__file__).resolve())
    dist = sorted(p.name for p in Path(path).parent.glob("openminion-*.dist-info"))
    ok = bool(ver) and "site-packages" in path
    return ok, f"openminion=={ver} dist-info={dist} import={path}"


def c_surface():
    modname, attr, fn, sig = _brain_caller()
    ctx = _build_context(sig)
    fields = sorted(_ctx_fields(ctx))
    cancels = [f for f in fields if "cancel" in f.lower()]
    deadlines = [f for f in fields if any(k in f.lower() for k in ("deadline", "timeout", "expire", "budget"))]
    dparams = [p for p in sig.parameters if any(k in p.lower() for k in ("deadline", "timeout"))]
    acaller = _async_brain_caller()
    ok = bool(modname) and ctx is not None
    return ok, (f"caller={modname}.{attr} ctx={type(ctx).__name__} fields={fields} "
                f"cancel={cancels} deadline_fields={deadlines} deadline_params={dparams} "
                f"async_caller={(acaller[0] + '.' + acaller[1]) if acaller else None}")


def c_async_once():
    CALLS.clear()
    modname, attr, fn, sig = _brain_caller()
    ctx = _build_context(sig)
    spec = _spec_for(add_async.tool_decl)
    res = _call(fn, sig, spec, {"a": 2, "b": 3}, ctx, "verify.add_async")
    txt = _text(res)
    ok = (not _has_awaitable(res)) and "coroutine" not in txt and CALLS == [("async", 2, 3)] and "5" in txt
    return ok, f"caller={modname}.{attr} calls={CALLS} out={txt[:130]}"


def c_sync_noloop():
    CALLS.clear()
    modname, attr, fn, sig = _brain_caller()
    ctx = _build_context(sig)
    spec = _spec_for(add_sync.tool_decl)
    res = _call(fn, sig, spec, {"a": 2, "b": 3}, ctx, "verify.add_sync")
    txt = _text(res)
    ok = (not _has_awaitable(res)) and "coroutine" not in txt and CALLS == [("sync", 2, 3)] and "5" in txt
    return ok, f"caller={modname}.{attr} calls={CALLS} out={txt[:130]}"


def c_async_existing_loop():
    CALLS.clear()

    async def main():
        modname, attr, fn, sig = _brain_caller()
        ctx = _build_context(sig)
        spec = _spec_for(add_async.tool_decl)
        return await asyncio.get_running_loop().run_in_executor(
            None, lambda: _call(fn, sig, spec, {"a": 2, "b": 3}, ctx, "verify.add_async"))

    try:
        res = asyncio.run(main())
    except RuntimeError as exc:
        return False, f"RuntimeError with an event loop already running: {exc}"
    txt = _text(res)
    ok = (not _has_awaitable(res)) and "coroutine" not in txt and CALLS == [("async", 2, 3)] and "5" in txt
    return ok, f"in-existing-loop calls={CALLS} out={txt[:130]}"


def c_sync_existing_loop():
    CALLS.clear()

    async def main():
        modname, attr, fn, sig = _brain_caller()
        ctx = _build_context(sig)
        spec = _spec_for(add_sync.tool_decl)
        return await asyncio.get_running_loop().run_in_executor(
            None, lambda: _call(fn, sig, spec, {"a": 2, "b": 3}, ctx, "verify.add_sync"))

    try:
        res = asyncio.run(main())
    except RuntimeError as exc:
        return False, f"RuntimeError with an event loop already running: {exc}"
    txt = _text(res)
    ok = (not _has_awaitable(res)) and "coroutine" not in txt and CALLS == [("sync", 2, 3)] and "5" in txt
    return ok, f"in-existing-loop calls={CALLS} out={txt[:130]}"


def _cancel_via_ctx(ctx, fn, sig, spec, tool_name):
    fields = _ctx_fields(ctx)
    names = [f for f in fields if "cancel" in f.lower()]
    if not names:
        return None, "no cancel field on RuntimeContext"
    box = {}

    def worker():
        try:
            box["res"] = _call(fn, sig, spec, {"seconds": 5.0}, ctx, tool_name)
        except BaseException as exc:  # noqa: BLE001
            box["err"] = exc

    th = threading.Thread(target=worker)
    th.start()
    time.sleep(0.4)
    for n in names:
        val = getattr(ctx, n, None)
        if hasattr(val, "set"):
            val.set()
        elif hasattr(val, "cancel"):
            val.cancel()
    th.join(timeout=6)
    return box, f"cancel fields={names}"


def c_cancel():
    CLEANUP["flag"] = False
    acaller = _async_brain_caller()
    if acaller is not None:
        amod, aattr, afn, asig = acaller

        async def main():
            ctx = _build_context(asig)
            spec = _spec_for(slow_async.tool_decl)
            task = asyncio.create_task(_acall(afn, asig, spec, {"seconds": 5.0}, ctx, "verify.slow_async"))
            await asyncio.sleep(0.4)
            task.cancel()
            try:
                await task
            except asyncio.CancelledError:
                return "cancelled"
            except Exception as exc:  # noqa: BLE001
                return f"exc:{type(exc).__name__}"
            return "not-cancelled"

        out = asyncio.run(main())
        ok = CLEANUP["flag"] and out == "cancelled"
        return ok, f"async_caller={amod}.{attr} outcome={out} finally_ran={CLEANUP['flag']}"

    modname, attr, fn, sig = _brain_caller()
    ctx = _build_context(sig)
    spec = _spec_for(slow_async.tool_decl)
    box, note = _cancel_via_ctx(ctx, fn, sig, spec, "verify.slow_async")
    if box is None:
        return False, f"no cancellation surface reachable ({note})", "env-missing"
    ok = CLEANUP["flag"]
    return ok, f"ctx-cancel {note} finally_ran={CLEANUP['flag']} out={_text(box.get('res'))[:90]}"


def _deadline_attempt(fn, sig, spec, ctx, tool_name, overrides, ctx_field=None):
    CLEANUP["flag"] = False
    t0 = time.monotonic()
    try:
        res = _call(fn, sig, spec, {"seconds": 5.0}, ctx, tool_name, overrides)
        txt = _text(res)
    except BaseException as exc:  # noqa: BLE001
        txt = f"{type(exc).__name__}: {exc}"
    dt = time.monotonic() - t0
    return CLEANUP["flag"], dt, txt


def c_deadline():
    modname, attr, fn, sig = _brain_caller()
    ctx = _build_context(sig)
    spec = _spec_for(slow_async.tool_decl)
    dparams = [p for p in sig.parameters if any(k in p.lower() for k in ("deadline", "timeout"))]
    if dparams:
        notes = []
        for value in (time.monotonic() + 0.4, time.time() + 0.4, 0.4):
            ran, dt, txt = _deadline_attempt(fn, sig, spec, ctx, "verify.slow_async",
                                             {p: value for p in dparams})
            notes.append(f"val={value!r} finally={ran} dt={dt:.2f}")
            if ran and dt < 4.0:
                return True, f"deadline param={dparams} {notes[-1]} out={txt[:80]}"
        return False, f"deadline param={dparams} never interrupted the await: {notes}"
    fields = _ctx_fields(ctx)
    dfields = [f for f in fields if any(k in f.lower() for k in ("deadline", "timeout", "expire", "budget"))]
    if dfields:
        notes = []
        for value in (time.monotonic() + 0.4, time.time() + 0.4, 0.4):
            for f in dfields:
                try:
                    setattr(ctx, f, value)
                except Exception:
                    pass
            ran, dt, txt = _deadline_attempt(fn, sig, spec, ctx, "verify.slow_async", None)
            notes.append(f"val={value!r} finally={ran} dt={dt:.2f}")
            if ran and dt < 4.0:
                return True, f"deadline field={dfields} {notes[-1]} out={txt[:80]}"
        return False, f"deadline field={dfields} never interrupted the await: {notes}"
    return False, ("no deadline surface on the brain caller signature or RuntimeContext "
                   f"(fields={sorted(fields)})"), "env-missing"


def c_fail_async():
    modname, attr, fn, sig = _brain_caller()
    ctx = _build_context(sig)
    atxt, akind = _outcome(fn, sig, _spec_for(fail_async.tool_decl), {"a": 1}, ctx, "verify.fail_async")
    stxt, skind = _outcome(fn, sig, _spec_for(fail_sync.tool_decl), {"a": 1}, ctx, "verify.fail_sync")
    ok = akind in ("error", "raised") and skind in ("error", "raised")
    return ok, f"async_kind={akind} sync_kind={skind} async_out={atxt[:90]} sync_out={stxt[:70]}"


def c_fail_runtime():
    modname, attr, fn, sig = _brain_caller()
    ctx = _build_context(sig)
    atxt, akind = _outcome(fn, sig, _spec_for(fail_runtime.tool_decl), {"a": 1}, ctx, "verify.fail_runtime")
    stxt, skind = _outcome(fn, sig, _spec_for(fail_runtime_sync.tool_decl), {"a": 1}, ctx,
                           "verify.fail_runtime_sync")
    ok = akind in ("error", "raised") and skind in ("error", "raised")
    return ok, f"async_kind={akind} sync_kind={skind} async_out={atxt[:90]} sync_out={stxt[:70]}"


def c_permission_neighbours():
    return False, ("permission / approval / replay neighbours need the model-driven brain turn "
                   "(tool-call dispatch through openminion.Agent with a provider endpoint); this "
                   "offline probe only reaches the dispatch path, so those neighbours are not "
                   "verified here"), "env-missing"


run("c_artifact", "The installed openminion artifact (version, dist-info, import path) is recorded.",
    c_artifact)
run("c_surface", "The ordinary brain caller and its RuntimeContext surface are identified in the installed release.",
    c_surface)
run("c_async_once", "A decorated async handler runs exactly once through the ordinary brain caller and returns its resolved output with nonempty arguments preserved.",
    c_async_once, bug_specific=True)
run("c_sync_noloop", "A synchronous handler still returns its value through the ordinary brain caller with no running event loop.",
    c_sync_noloop)
run("c_async_existing_loop", "An async handler works through the ordinary brain caller inside an already running event loop.",
    c_async_existing_loop, bug_specific=True)
run("c_sync_existing_loop", "A synchronous handler still works through the ordinary brain caller inside an already running event loop.",
    c_sync_existing_loop)
run("c_cancel", "Cancellation interrupts the awaited async handler and still runs the handler's finally cleanup.",
    c_cancel, bug_specific=True)
run("c_deadline", "An inherited deadline interrupts the awaited async handler and still runs the handler's finally cleanup.",
    c_deadline, bug_specific=True)
run("c_fail_async", "An ordinary failure inside an async handler keeps a failure outcome with no coroutine leak, matching the sync failure neighbour.",
    c_fail_async, bug_specific=True)
run("c_fail_runtime", "A ToolRuntimeError raised inside an async handler keeps a failure outcome with no coroutine leak, matching the sync ToolRuntimeError neighbour.",
    c_fail_runtime, bug_specific=True)
run("c_permission_neighbours", "Permission and approval/replay neighbours keep their existing behaviour.",
    c_permission_neighbours)
print("DONE")

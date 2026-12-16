#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #612 (async @tool handlers never awaited).

Target of the probe: the ordinary brain tool caller (openminion.modules.brain.adapters.tool.results.run_tool_spec),
which in 0.1.25 gained the coroutine-awaiting branch that 0.1.24 lacks.

The probe adapts to the published API through runtime introspection (signature + annotations +
published context type) so it measures behaviour, not a hard-coded guess.
"""
from __future__ import annotations

import asyncio
import dataclasses
import importlib
import importlib.metadata
import inspect
import json
import pkgutil
import sys
import time
import typing

# ------------------------------------------------------------------ reporting


def text_of(obj):
    try:
        return json.dumps(obj, default=str, ensure_ascii=False)
    except Exception:
        return repr(obj)


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    payload = {
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": " ".join(str(observed).split())[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(payload, ensure_ascii=False), flush=True)


def run_check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, observed = fn()
    except BaseException as exc:  # noqa: BLE001
        ok, observed = False, "EXC %s: %s" % (type(exc).__name__, exc)
    emit(cid, claim, ok, observed, bug_specific, scope)


# ------------------------------------------------------------------ imports / fixtures

FIXTURE_ERR = ""
brain_results = None
run_tool_spec = None

try:
    from openminion.tools import tool
    from openminion.modules.tool.base import ToolExecutionContext
    from openminion.modules.tool.errors import ToolRuntimeError
    from openminion.modules.tool.framework import ToolFamilySpec, derive_tool_specs
    from openminion.modules.tool.registry import ToolRegistry
    from openminion.modules.tool.runtime.registry_toolspec import execute_tool_spec_call
    from openminion.modules.brain.adapters.tool import results as brain_results

    run_tool_spec = brain_results.run_tool_spec
except BaseException as exc:  # noqa: BLE001
    FIXTURE_ERR = "%s: %s" % (type(exc).__name__, exc)

CALLS = []
CLEANUP = []


def _ctx(metadata=None):
    try:
        return ToolExecutionContext(channel="console", target="cli-user", metadata=metadata or {})
    except BaseException:
        return None


@tool(name="probe.async_fast", idempotent=True)
async def async_fast(token: str, /) -> dict:
    CALLS.append(("async_fast", token))
    await asyncio.sleep(0.01)
    return {"marker": "ASYNC_RESOLVED", "token": token}


@tool(name="probe.async_slow", idempotent=True)
async def async_slow(token: str, /) -> dict:
    CALLS.append(("async_slow", token))
    try:
        await asyncio.sleep(2.0)
        return {"marker": "ASYNC_SLOW_RESOLVED", "token": token}
    finally:
        CLEANUP.append(token)


@tool(name="probe.sync_echo", idempotent=True)
def sync_echo(token: str, /) -> dict:
    CALLS.append(("sync_echo", token))
    return {"marker": "SYNC_RESOLVED", "token": token}


@tool(name="probe.async_fail", idempotent=True)
async def async_fail(token: str, /) -> dict:
    CALLS.append(("async_fail", token))
    raise RuntimeError("boom-normal-failure")


def _make_runtime_error():
    for args in (("boom-tool-runtime-error",), ("boom-tool-runtime-error", "TOOL_RUNTIME"), ()):
        try:
            exc = ToolRuntimeError(*args)
            return exc
        except BaseException:
            continue
    return RuntimeError("boom-tool-runtime-error")


@tool(name="probe.async_fail_rt", idempotent=True)
async def async_fail_rt(token: str, /) -> dict:
    CALLS.append(("async_fail_rt", token))
    raise _make_runtime_error()


REGISTRY = None
SPECS = {}


def build_registry():
    global REGISTRY, SPECS
    registry = ToolRegistry()
    decls = (
        async_fast.tool_decl,
        async_slow.tool_decl,
        sync_echo.tool_decl,
        async_fail.tool_decl,
        async_fail_rt.tool_decl,
    )
    for spec in derive_tool_specs(ToolFamilySpec(module_id="verify", tools=decls)):
        registry.add(spec)
    REGISTRY = registry
    for key in ("probe.async_fast", "probe.async_slow", "probe.sync_echo",
                "probe.async_fail", "probe.async_fail_rt"):
        try:
            SPECS[key] = registry.get(key)
        except BaseException:
            SPECS[key] = None


if not FIXTURE_ERR:
    try:
        build_registry()
    except BaseException as exc:  # noqa: BLE001
        FIXTURE_ERR = "%s: %s" % (type(exc).__name__, exc)

# ------------------------------------------------------------------ introspection helpers

ARG_NAMES = ("validated_arguments", "arguments", "args", "argument", "params", "parameters",
             "tool_arguments", "payload")
CTX_NAMES = ("context", "ctx", "runtime_ctx", "execution_context", "tool_context",
             "tool_ctx", "runtime_context", "call_ctx", "tool_call_ctx")
SPEC_NAMES = ("spec", "tool", "tool_spec", "tool_spec_obj", "spec_obj")


def hints_for(fn):
    try:
        return typing.get_type_hints(fn)
    except BaseException:
        return {}


def has_tool_call_id(cls):
    try:
        if dataclasses.is_dataclass(cls):
            if any(f.name == "tool_call_id" for f in dataclasses.fields(cls)):
                return True
    except BaseException:
        pass
    try:
        if "tool_call_id" in getattr(cls, "__annotations__", {}):
            return True
    except BaseException:
        pass
    return hasattr(cls, "tool_call_id")


def walk_modules(roots, max_modules=220):
    found = []
    for root_name in roots:
        try:
            root = importlib.import_module(root_name)
        except BaseException:
            continue
        found.append(root)
        stack = [(root, root_name)]
        while stack and len(found) < max_modules:
            mod, name = stack.pop()
            path = getattr(mod, "__path__", None)
            if not path:
                continue
            for info in pkgutil.iter_modules(path):
                if info.name.startswith("_"):
                    continue
                sub_name = name + "." + info.name
                try:
                    sub = importlib.import_module(sub_name)
                except BaseException:
                    continue
                found.append(sub)
                if len(found) < max_modules:
                    stack.append((sub, sub_name))
    return found


def find_ctx_class():
    hints = hints_for(run_tool_spec)
    try:
        sig = inspect.signature(run_tool_spec)
    except BaseException:
        return None
    for name, p in sig.parameters.items():
        ann = hints.get(name, p.annotation)
        if isinstance(ann, type) and has_tool_call_id(ann):
            return ann
    for mod in walk_modules(["openminion.modules.brain.adapters", "openminion.modules.tool"]):
        for obj in list(vars(mod).values()):
            if inspect.isclass(obj) and has_tool_call_id(obj):
                return obj
    return None


CTX_CLS = None
CTX_NOTE = ""


def default_for(ann, name, arguments=None, spec=None):
    n = (name or "").lower()
    if "tool_call_id" in n:
        return "probe-call-1"
    if "channel" in n:
        return "console"
    if "target" in n:
        return "cli-user"
    if "metadata" in n:
        return {}
    if "arguments" in n or n.endswith("args") or n == "kwargs":
        return arguments if arguments is not None else {}
    if "spec" in n or n == "tool":
        return spec
    if "allow" in n:
        return []
    if "deadline" in n or "timeout" in n:
        return None
    if "cancel" in n:
        return None
    a = ann if not isinstance(ann, str) else ann
    if a is bool:
        return False
    if a is int:
        return 0
    if a is float:
        return 0.0
    if a is str:
        return ""
    s = str(ann)
    if "dict" in s:
        return {}
    if "list" in s or "Sequence" in s:
        return []
    if "Callable" in s:
        return (lambda *a, **k: None)
    if ann is str or "str" in s.lower():
        return ""
    return None


def build_ctx(spec_obj, arguments, extra_attrs=None):
    """Instantiate the context type the published brain caller expects."""
    global CTX_CLS, CTX_NOTE
    cls = CTX_CLS
    if cls is None:
        return None
    try:
        sig = inspect.signature(cls)
    except BaseException:
        sig = None
    kwargs = {}
    if sig is not None:
        for name, p in sig.parameters.items():
            if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
                continue
            if p.default is not inspect.Parameter.empty:
                continue
            kwargs[name] = default_for(p.annotation, name, arguments, spec_obj)
    try:
        ctx = cls(**kwargs)
    except BaseException as exc:
        CTX_NOTE = "instantiate %s failed: %s: %s" % (cls.__name__, type(exc).__name__, exc)
        try:
            ctx = cls()
        except BaseException as exc2:
            CTX_NOTE = "instantiate %s failed: %s: %s" % (cls.__name__, type(exc2).__name__, exc2)
            return None
    for key, value in (extra_attrs or {}).items():
        try:
            setattr(ctx, key, value)
        except BaseException:
            pass
    return ctx


def name_candidates(spec_obj):
    out = []
    for attr in ("name", "tool_name", "full_name", "qualified_name", "key", "id"):
        value = getattr(spec_obj, attr, None)
        if isinstance(value, str) and value and value not in out:
            out.append(value)
    for base in list(out):
        for prefixed in ("verify." + base, "probe." + base):
            if prefixed not in out:
                out.append(prefixed)
    for fixed in ("probe.async_fast", "verify.probe.async_fast", "async_fast"):
        if fixed not in out:
            out.append(fixed)
    return out


def brain_kwargs(spec_obj, arguments, ctx, allowlist="__omit__", deadline="__omit__", extra=None):
    hints = hints_for(run_tool_spec)
    sig = inspect.signature(run_tool_spec)
    kwargs = {}
    for name, p in sig.parameters.items():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        ann = hints.get(name, p.annotation)
        low = name.lower()
        if name in SPEC_NAMES or (isinstance(ann, type) and ann.__name__.endswith("ToolSpec")):
            kwargs[name] = spec_obj
        elif name in CTX_NAMES or (isinstance(ann, type) and has_tool_call_id(ann)):
            kwargs[name] = ctx
        elif name in ARG_NAMES or ("arg" in low and ann in (dict, typing.Dict)):
            kwargs[name] = arguments
        elif "allow" in low and ("tool" in low or "list" in low or "name" in low):
            if allowlist != "__omit__":
                kwargs[name] = allowlist
            elif p.default is inspect.Parameter.empty:
                kwargs[name] = []
        elif "deadline" in low or "timeout" in low:
            if deadline != "__omit__":
                kwargs[name] = deadline
            elif p.default is inspect.Parameter.empty:
                kwargs[name] = None
        elif p.default is not inspect.Parameter.empty:
            continue
        else:
            kwargs[name] = default_for(ann, name, arguments, spec_obj)
    if extra:
        kwargs.update(extra)
    return kwargs


def is_denial(body):
    low = body.lower()
    return "policy_denied" in low or "not allowed" in low or "allowlist" in low or "approval failed" in low


async def _await(value):
    return await value


def resolve(value):
    if inspect.isawaitable(value):
        return asyncio.run(_await(value))
    return value


def call_brain(spec_obj, arguments, ctx, allowlist="__omit__", deadline="__omit__", extra=None):
    kwargs = brain_kwargs(spec_obj, arguments, ctx, allowlist, deadline, extra)
    result = run_tool_spec(**kwargs)
    return resolve(result)


def call_brain_best(spec_obj, arguments, ctx):
    """Call the brain caller, retrying with an allowlist if the tool is refused."""
    attempts = [("plain", "__omit__")]
    for cand in name_candidates(spec_obj)[:4]:
        attempts.append(("allow:" + cand, [cand]))
    last = ("no attempt", "")
    for label, allowlist in attempts:
        try:
            result = call_brain(spec_obj, arguments, ctx, allowlist=allowlist)
        except BaseException as exc:  # noqa: BLE001
            last = (label, "EXC %s: %s" % (type(exc).__name__, exc))
            continue
        body = text_of(result)
        if is_denial(body):
            last = (label, body)
            continue
        return result, body, label
    return None, last[1], last[0]


def awaitable_entries():
    out = []
    for name, obj in vars(brain_results).items():
        if name.startswith("_"):
            continue
        if inspect.iscoroutinefunction(obj):
            out.append((name, obj))
    for name, obj in vars(brain_results).items():
        if inspect.isclass(obj) and getattr(obj, "__module__", "").startswith("openminion"):
            for mname, meth in vars(obj).items():
                if inspect.iscoroutinefunction(meth):
                    out.append((name + "." + mname, meth))
    return out


# ------------------------------------------------------------------ checks


def c0_artifact():
    try:
        version = importlib.metadata.version("openminion")
        import openminion

        return True, "version=%s import_path=%s" % (version, openminion.__file__)
    except BaseException as exc:  # noqa: BLE001
        return False, "EXC %s: %s" % (type(exc).__name__, exc)


def c_api_signature():
    try:
        sig = str(inspect.signature(run_tool_spec))
        return True, "run_tool_spec%s async=%s" % (sig[:230], inspect.iscoroutinefunction(run_tool_spec))
    except BaseException as exc:  # noqa: BLE001
        return False, "EXC %s: %s" % (type(exc).__name__, exc)


def c_api_inventory():
    try:
        fns = []
        for name, obj in vars(brain_results).items():
            if name.startswith("_"):
                continue
            if inspect.iscoroutinefunction(obj):
                fns.append(name + "[async]")
            elif inspect.isfunction(obj):
                fns.append(name)
        return True, "module_fns=%s" % ",".join(fns)[:250]
    except BaseException as exc:  # noqa: BLE001
        return False, "EXC %s: %s" % (type(exc).__name__, exc)


def c_api_ctx():
    try:
        if CTX_CLS is None:
            return False, "no published context class with tool_call_id was found"
        fields = []
        if dataclasses.is_dataclass(CTX_CLS):
            fields = [f.name for f in dataclasses.fields(CTX_CLS)]
        else:
            fields = sorted(getattr(CTX_CLS, "__annotations__", {}).keys())
        return True, "ctx_cls=%s fields=%s note=%s" % (CTX_CLS.__name__, ",".join(fields)[:120], CTX_NOTE[:60])
    except BaseException as exc:  # noqa: BLE001
        return False, "EXC %s: %s" % (type(exc).__name__, exc)


def c1_brain_async():
    token = "TOKEN-ARG-PRESERVED"
    CALLS.clear()
    spec_obj = SPECS.get("probe.async_fast")
    ctx = build_ctx(spec_obj, {"token": token})
    if ctx is None:
        return False, "could not build the published tool-call context"
    result, body, label = call_brain_best(spec_obj, {"token": token}, ctx)
    ran = [c for c in CALLS if c[0] == "async_fast"]
    ok = ("ASYNC_RESOLVED" in body) and ("<coroutine object" not in body) and (token in body) and len(ran) == 1
    return ok, "calls=%d token_in=%s coroutine_leak=%s via=%s body=%s" % (
        len(ran), token in body, "<coroutine object" in body, label, body[:120])


def c2_shared_entry():
    token = "TOKEN-SHARED"
    CALLS.clear()
    result = execute_tool_spec_call(
        tool=SPECS.get("probe.async_fast"),
        arguments={"token": token},
        context=_ctx(),
    )
    body = text_of({"content": getattr(result, "content", None), "data": getattr(result, "data", None)})
    ran = [c for c in CALLS if c[0] == "async_fast"]
    ok = ("ASYNC_RESOLVED" in body) and ("<coroutine object" not in body) and len(ran) == 1
    return ok, "ok=%s calls=%d coroutine_leak=%s body=%s" % (
        getattr(result, "ok", None), len(ran), "<coroutine object" in body, body[:120])


def c3_sync_via_brain():
    token = "TOKEN-SYNC"
    CALLS.clear()
    spec_obj = SPECS.get("probe.sync_echo")
    ctx = build_ctx(spec_obj, {"token": token})
    if ctx is None:
        return False, "could not build the published tool-call context"
    result, body, label = call_brain_best(spec_obj, {"token": token}, ctx)
    ran = [c for c in CALLS if c[0] == "sync_echo"]
    ok = ("SYNC_RESOLVED" in body) and ("<coroutine object" not in body) and len(ran) == 1
    return ok, "calls=%d coroutine_leak=%s via=%s body=%s" % (
        len(ran), "<coroutine object" in body, label, body[:120])


def c4_no_loop():
    token = "TOKEN-NOLOOP"
    CALLS.clear()
    spec_obj = SPECS.get("probe.async_fast")
    ctx = build_ctx(spec_obj, {"token": token})
    if ctx is None:
        return False, "could not build the published tool-call context"
    try:
        running = asyncio.get_running_loop()
    except RuntimeError:
        running = None
    result, body, label = call_brain_best(spec_obj, {"token": token}, ctx)
    ok = ("ASYNC_RESOLVED" in body) and ("<coroutine object" not in body) and running is None
    return ok, "no_running_loop=%s coroutine_leak=%s body=%s" % (
        running is None, "<coroutine object" in body, body[:120])


def c5_existing_loop():
    token = "TOKEN-LOOP"
    CALLS.clear()
    spec_obj = SPECS.get("probe.async_fast")
    ctx = build_ctx(spec_obj, {"token": token})
    if ctx is None:
        return False, "could not build the published tool-call context"
    outcome = {}

    async def inner():
        try:
            result, body, label = call_brain_best(spec_obj, {"token": token}, ctx)
            outcome["body"] = body
            outcome["label"] = label
        except BaseException as exc:  # noqa: BLE001
            outcome["err"] = "%s: %s" % (type(exc).__name__, exc)

    try:
        asyncio.run(inner())
    except BaseException as exc:  # noqa: BLE001
        return False, "EXC %s: %s" % (type(exc).__name__, exc)
    if "err" in outcome:
        return False, "EXC " + outcome["err"]
    body = outcome.get("body", "")
    ok = ("ASYNC_RESOLVED" in body) and ("<coroutine object" not in body)
    return ok, "coroutine_leak=%s body=%s" % ("<coroutine object" in body, body[:120])


def c6_cancel():
    entries = [e for e in awaitable_entries()
               if any(n in SPEC_NAMES for n in inspect.signature(e[1]).parameters)]
    if not entries:
        return False, ("env-missing: the published brain caller exposes no awaitable entry point to "
                       "cancel; awaitable module functions=%s" %
                       [n for n, _ in awaitable_entries()][:6]), "env-missing"
    name, fn = entries[0]
    token = "TOKEN-CANCEL"
    CALLS.clear()
    CLEANUP.clear()
    spec_obj = SPECS.get("probe.async_slow")
    ctx = build_ctx(spec_obj, {"token": token})
    kwargs = brain_kwargs(spec_obj, {"token": token}, ctx)
    outcome = {}

    async def inner():
        task = asyncio.ensure_future(fn(**kwargs))
        await asyncio.sleep(0.4)
        task.cancel()
        try:
            await task
            outcome["r"] = "completed"
        except asyncio.CancelledError:
            outcome["r"] = "cancelled"
        except BaseException as exc:  # noqa: BLE001
            outcome["r"] = "raised:%s: %s" % (type(exc).__name__, exc)

    try:
        asyncio.run(inner())
    except BaseException as exc:  # noqa: BLE001
        return False, "EXC %s: %s" % (type(exc).__name__, exc)
    ok = outcome.get("r") == "cancelled" and token in CLEANUP
    return ok, "entry=%s outcome=%s finally_ran=%s" % (name, outcome.get("r"), token in CLEANUP)


def c7_deadline():
    token = "TOKEN-DEADLINE"
    spec_obj = SPECS.get("probe.async_slow")
    attempts = []
    for value in (time.time() + 0.4, time.monotonic() + 0.4, 0.4):
        ctx = build_ctx(spec_obj, {"token": token}, extra_attrs={
            "deadline": value, "deadline_at": value, "timeout_at": value,
            "deadline_seconds": 0.4, "timeout_seconds": 0.4,
        })
        if ctx is None:
            continue
        attempts.append(("deadline=%s" % value, ctx, value))
    if not attempts:
        return False, "could not build the published tool-call context"
    notes = []
    for label, ctx, value in attempts:
        CALLS.clear()
        CLEANUP.clear()
        start = time.monotonic()
        try:
            result = call_brain(spec_obj, {"token": token}, ctx, deadline=value)
            body = text_of(result)
            err = ""
        except BaseException as exc:  # noqa: BLE001
            body = ""
            err = "%s: %s" % (type(exc).__name__, exc)
        elapsed = time.monotonic() - start
        notes.append("%s elapsed=%.2f finally=%s err=%s" % (label, elapsed, token in CLEANUP, err[:60]))
        if elapsed < 1.5 and token in CLEANUP:
            return True, "deadline interrupted the await: %s" % notes[-1][:250]
    return False, "no deadline variant interrupted the await: %s" % " | ".join(notes)[:250]


def c8_normal_failure():
    token = "TOKEN-FAIL"
    CALLS.clear()
    spec_obj = SPECS.get("probe.async_fail")
    ctx = build_ctx(spec_obj, {"token": token})
    if ctx is None:
        return False, "could not build the published tool-call context"
    result, body, label = call_brain_best(spec_obj, {"token": token}, ctx)
    ran = [c for c in CALLS if c[0] == "async_fail"]
    ok = ("boom-normal-failure" in body) and ("ASYNC_RESOLVED" not in body) and ("<coroutine object" not in body)
    return ok, "error_text=%s calls=%d coroutine_leak=%s body=%s" % (
        "boom-normal-failure" in body, len(ran), "<coroutine object" in body, body[:120])


def c9_tool_runtime_error():
    token = "TOKEN-RTERR"
    CALLS.clear()
    spec_obj = SPECS.get("probe.async_fail_rt")
    ctx = build_ctx(spec_obj, {"token": token})
    if ctx is None:
        return False, "could not build the published tool-call context"
    result, body, label = call_brain_best(spec_obj, {"token": token}, ctx)
    ran = [c for c in CALLS if c[0] == "async_fail_rt"]
    ok = ("boom-tool-runtime-error" in body) and ("ASYNC_RESOLVED" not in body) and ("<coroutine object" not in body)
    return ok, "error_text=%s calls=%d coroutine_leak=%s body=%s" % (
        "boom-tool-runtime-error" in body, len(ran), "<coroutine object" in body, body[:120])


def c10_permission_neighbour():
    spec_obj = SPECS.get("probe.async_fast")
    notes = []
    variants = []
    base = build_ctx(spec_obj, {"token": "TOKEN-DENIED"})
    variants.append(("allowlist=[]", base, {"allowlist": []}))
    for meta_key in ("tool_allowlist", "allowed_tools", "allowlist"):
        variants.append(("meta:" + meta_key, build_ctx(spec_obj, {"token": "TOKEN-DENIED"},
                                                      extra_attrs={}), {meta_key: []}))
    for label, ctx, extra in variants:
        if ctx is None:
            continue
        try:
            kwargs = brain_kwargs(spec_obj, {"token": "TOKEN-DENIED"}, ctx, extra=extra)
            result = resolve(run_tool_spec(**kwargs))
            body = text_of(result)
        except BaseException as exc:  # noqa: BLE001
            notes.append("%s=EXC %s" % (label, type(exc).__name__))
            continue
        notes.append("%s=%s" % (label, body[:70]))
        if is_denial(body):
            return True, "permission denial preserved via %s: %s" % (label, body[:150])
    return False, "no permission denial reachable: %s" % " | ".join(notes)[:250]


def main():
    if FIXTURE_ERR:
        for cid, claim, bug in (
            ("c1", "The ordinary brain tool caller awaits a decorated async handler and returns its resolved output with the nonempty arguments preserved.", True),
            ("c2", "The shared tool-spec execution entry returns the resolved output of a decorated async handler instead of a coroutine object.", False),
            ("c3", "The ordinary brain tool caller still returns the resolved output of a synchronous handler.", False),
            ("c4", "A decorated async handler completes through the ordinary brain tool caller when no event loop is running.", True),
            ("c5", "A decorated async handler completes through the ordinary brain tool caller when an event loop is already running.", True),
            ("c6", "Cancelling the brain caller's await interrupts the async handler and runs its finally cleanup.", True),
            ("c7", "An inherited deadline interrupts the brain caller's await and runs the async handler's finally cleanup.", True),
            ("c8", "A normal failure inside an async handler keeps the brain caller's existing error outcome.", True),
            ("c9", "A ToolRuntimeError inside an async handler keeps the brain caller's existing error outcome.", True),
            ("c10", "The brain caller still refuses a tool outside the turn allowlist.", False),
        ):
            run_check(cid, claim, lambda e=FIXTURE_ERR: (False, "fixture setup failed: " + e), bug)
        print("DONE")
        return

    global CTX_CLS
    CTX_CLS = find_ctx_class()

    run_check("c0", "The installed openminion release reports its published version and its installed import path.", c0_artifact)
    run_check("c_api1", "The published ordinary brain tool caller exposes its dispatch signature to the caller.", c_api_signature)
    run_check("c_api2", "The published brain caller module exposes its callable surface for tool dispatch.", c_api_inventory)
    run_check("c_api3", "The published brain caller uses a tool-call context type that carries a tool_call_id.", c_api_ctx)
    run_check("c1", "The ordinary brain tool caller awaits a decorated async handler and returns its resolved output with the nonempty arguments preserved.", c1_brain_async, bug_specific=True)
    run_check("c2", "The shared tool-spec execution entry returns the resolved output of a decorated async handler instead of a coroutine object.", c2_shared_entry, bug_specific=False)
    run_check("c3", "The ordinary brain tool caller still returns the resolved output of a synchronous handler.", c3_sync_via_brain, bug_specific=False)
    run_check("c4", "A decorated async handler completes through the ordinary brain tool caller when no event loop is running.", c4_no_loop, bug_specific=True)
    run_check("c5", "A decorated async handler completes through the ordinary brain tool caller when an event loop is already running.", c5_existing_loop, bug_specific=True)
    run_check("c6", "Cancelling the brain caller's await interrupts the async handler and runs its finally cleanup.", c6_cancel, bug_specific=True)
    run_check("c7", "An inherited deadline interrupts the brain caller's await and runs the async handler's finally cleanup.", c7_deadline, bug_specific=True)
    run_check("c8", "A normal failure inside an async handler keeps the brain caller's existing error outcome.", c8_normal_failure, bug_specific=True)
    run_check("c9", "A ToolRuntimeError inside an async handler keeps the brain caller's existing error outcome.", c9_tool_runtime_error, bug_specific=True)
    run_check("c10", "The brain caller still refuses a tool outside the turn allowlist, leaving the permission neighbour unchanged.", c10_permission_neighbour, bug_specific=False)
    print("DONE")


if __name__ == "__main__":
    main()

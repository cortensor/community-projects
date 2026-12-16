#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #612 (async @tool handlers never awaited).

Contract under test (maintainer acceptance note for #833, first published in 0.1.25):
  * a decorated async handler executes once and returns its resolved output, with nonempty arguments preserved;
  * synchronous and async calls work in no-loop and existing-loop contexts;
  * cancellation and an inherited deadline interrupt the await and run the handler's finally cleanup;
  * normal failures and ToolRuntimeError keep their existing event/outcome behaviour, with the permission neighbour unchanged.
"""
from __future__ import annotations

import asyncio
import dataclasses
import importlib
import importlib.metadata
import inspect
import json
import pathlib
import sys
import threading

# ----------------------------------------------------------------- reporting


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


def text_of(obj):
    try:
        return json.dumps(obj, default=str, ensure_ascii=False)
    except Exception:
        return repr(obj)


# ----------------------------------------------------------------- imports

IMPORTS_OK = False
IMPORT_ERR = ""
try:
    from openminion.tools import tool
    from openminion.modules.tool.base import ToolExecutionContext
    from openminion.modules.tool.errors import ToolRuntimeError
    from openminion.modules.tool.framework import ToolFamilySpec, derive_tool_specs
    from openminion.modules.tool.registry import ToolRegistry
    from openminion.modules.tool.runtime.registry_toolspec import execute_tool_spec_call

    IMPORTS_OK = True
except BaseException as exc:  # noqa: BLE001
    IMPORT_ERR = "%s: %s" % (type(exc).__name__, exc)

brain_results = None
BRAIN_ERR = ""
if IMPORTS_OK:
    try:
        from openminion.modules.brain.adapters.tool import results as brain_results
    except BaseException as exc:  # noqa: BLE001
        BRAIN_ERR = "%s: %s" % (type(exc).__name__, exc)
        try:
            import openminion as _om

            _p = pathlib.Path(_om.__file__).parent / "modules" / "brain" / "adapters" / "tool" / "results.py"
            _spec = importlib.util.spec_from_file_location("brain_results", _p)
            brain_results = importlib.util.module_from_spec(_spec)
            _spec.loader.exec_module(brain_results)
            BRAIN_ERR = ""
        except BaseException as exc2:  # noqa: BLE001
            BRAIN_ERR = "%s: %s" % (type(exc2).__name__, exc2)

# ----------------------------------------------------------------- fixtures

CALLS = []
CLEANUP = []


def _ctx(metadata=None):
    return ToolExecutionContext(channel="console", target="cli-user", metadata=metadata or {})


@tool(name="probe.async_fast", idempotent=True)
async def async_fast(token: str, /) -> dict:
    CALLS.append(("async_fast", token))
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


_RT_EXC = None


def _rt_exc():
    global _RT_EXC
    if _RT_EXC is None:
        try:
            _RT_EXC = ToolRuntimeError("boom-tool-runtime-error")
        except BaseException:  # noqa: BLE001
            _RT_EXC = ToolRuntimeError("boom-tool-runtime-error", "TOOL_RUNTIME")
    return _RT_EXC


@tool(name="probe.async_fail", idempotent=True)
async def async_fail(token: str, /) -> dict:
    CALLS.append(("async_fail", token))
    raise RuntimeError("boom-normal-failure")


@tool(name="probe.async_fail_rt", idempotent=True)
async def async_fail_rt(token: str, /) -> dict:
    CALLS.append(("async_fail_rt", token))
    raise _rt_exc()


def build_registry(*decls):
    registry = ToolRegistry()
    for spec in derive_tool_specs(ToolFamilySpec(module_id="verify", tools=decls)):
        registry.add(spec)
    return registry


REGISTRY = build_registry(
    async_fast.tool_decl,
    async_slow.tool_decl,
    sync_echo.tool_decl,
    async_fail.tool_decl,
    async_fail_rt.tool_decl,
)

SPEC_NAMES = {"spec", "tool", "tool_spec", "tool_spec_obj", "spec_obj", "tool_object"}
ARG_NAMES = {
    "arguments", "validated_arguments", "args", "argument", "params", "parameters",
    "payload", "tool_arguments", "arguments_dict", "input", "inputs",
}
CTX_NAMES = {
    "context", "ctx", "runtime_ctx", "execution_context", "tool_context", "tool_ctx",
    "runtime_context",
}
ALLOW_NAMES = {"allowed_tools", "allowlist", "tool_allowlist", "allowed_tool_names", "tool_allow"}
DEADLINE_NAMES = {"deadline", "timeout", "timeout_seconds", "deadline_seconds"}


def brain_entry():
    fn = getattr(brain_results, "run_tool_spec", None)
    if fn is not None:
        return fn
    raise AttributeError("brain_results.run_tool_spec missing")


def brain_kwargs(spec_obj, arguments, ctx, **overrides):
    fn = brain_entry()
    sig = inspect.signature(fn)
    kwargs = {}
    for name, p in sig.parameters.items():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if name in SPEC_NAMES:
            kwargs[name] = spec_obj
        elif name in ARG_NAMES:
            kwargs[name] = arguments
        elif name in CTX_NAMES:
            kwargs[name] = ctx
        elif name in ALLOW_NAMES:
            kwargs[name] = []
        elif p.default is not inspect.Parameter.empty:
            continue
        else:
            kwargs[name] = None
    kwargs.update(overrides)
    return kwargs


def brain_invoke(spec_obj, arguments, ctx, **overrides):
    return brain_entry()(**brain_kwargs(spec_obj, arguments, ctx, **overrides))


def resolve(value):
    """Resolve an awaitable outside a running loop."""
    if not inspect.isawaitable(value):
        return value
    return asyncio.run(_await(value))


async def _await(value):
    return await value


def async_brain_entry():
    """Find an awaitable brain entry point that takes a tool spec (for cancel/deadline)."""
    fn = brain_entry()
    if inspect.iscoroutinefunction(fn):
        return fn
    for name, obj in vars(brain_results).items():
        if name.startswith("_") or not inspect.iscoroutinefunction(obj):
            continue
        try:
            params = set(inspect.signature(obj).parameters)
        except (TypeError, ValueError):
            continue
        if params & SPEC_NAMES:
            return obj
    return None


def discovery():
    try:
        fn = brain_entry()
        sig = str(inspect.signature(fn))
        is_async = inspect.iscoroutinefunction(fn)
    except BaseException as exc:  # noqa: BLE001
        return "brain caller unavailable: %s: %s" % (type(exc).__name__, exc)
    async_names = [n for n, o in vars(brain_results).items() if inspect.iscoroutinefunction(o)]
    return "async=%s sig=%s async_fns=%s" % (is_async, sig[:150], async_names[:8])


# ----------------------------------------------------------------- checks


def c0_artifact():
    try:
        version = importlib.metadata.version("openminion")
        import openminion

        return True, "version=%s import_path=%s" % (version, openminion.__file__)
    except BaseException as exc:  # noqa: BLE001
        return False, "EXC %s: %s" % (type(exc).__name__, exc)


def c1_brain_async():
    token = "TOKEN-ARG-PRESERVED"
    CALLS.clear()
    spec_obj = REGISTRY.get("probe.async_fast")
    result = resolve(brain_invoke(spec_obj, {"token": token}, _ctx()))
    body = text_of(result)
    ran = [c for c in CALLS if c[0] == "async_fast"]
    ok = ("ASYNC_RESOLVED" in body) and ("<coroutine object" not in body) and (token in body) and len(ran) == 1
    return ok, "calls=%d marker=%s coroutine_leak=%s body=%s" % (
        len(ran), "ASYNC_RESOLVED" in body, "<coroutine object" in body, body[:150])


def c2_shared_entry():
    token = "TOKEN-SHARED"
    CALLS.clear()
    result = execute_tool_spec_call(
        tool=REGISTRY.get("probe.async_fast"),
        arguments={"token": token},
        context=_ctx(),
    )
    body = text_of({"content": getattr(result, "content", None), "data": getattr(result, "data", None)})
    ran = [c for c in CALLS if c[0] == "async_fast"]
    ok = ("ASYNC_RESOLVED" in body) and ("<coroutine object" not in body) and len(ran) == 1
    return ok, "ok=%s calls=%d coroutine_leak=%s body=%s" % (
        getattr(result, "ok", None), len(ran), "<coroutine object" in body, body[:150])


def c3_sync_regression():
    token = "TOKEN-SYNC"
    CALLS.clear()
    result = resolve(brain_invoke(REGISTRY.get("probe.sync_echo"), {"token": token}, _ctx()))
    body = text_of(result)
    ran = [c for c in CALLS if c[0] == "sync_echo"]
    ok = ("SYNC_RESOLVED" in body) and len(ran) == 1
    return ok, "calls=%d body=%s" % (len(ran), body[:150])


def c4_no_loop():
    token = "TOKEN-NOLOOP"
    CALLS.clear()
    result = resolve(brain_invoke(REGISTRY.get("probe.async_fast"), {"token": token}, _ctx()))
    body = text_of(result)
    ok = "ASYNC_RESOLVED" in body and "<coroutine object" not in body
    return ok, "marker=%s body=%s" % ("ASYNC_RESOLVED" in body, body[:150])


def c5_existing_loop():
    token = "TOKEN-LOOP"
    CALLS.clear()

    async def inner():
        res = brain_invoke(REGISTRY.get("probe.async_fast"), {"token": token}, _ctx())
        if inspect.isawaitable(res):
            res = await res
        return res

    try:
        result = asyncio.run(inner())
    except BaseException as exc:  # noqa: BLE001
        return False, "EXC %s: %s" % (type(exc).__name__, exc)
    body = text_of(result)
    ok = "ASYNC_RESOLVED" in body and "<coroutine object" not in body
    return ok, "marker=%s body=%s" % ("ASYNC_RESOLVED" in body, body[:150])


def c6_cancel():
    entry = async_brain_entry()
    if entry is None:
        return False, "no awaitable brain entry point exposed by the published package to cancel"
    token = "TOKEN-CANCEL"
    CALLS.clear()
    CLEANUP.clear()
    kwargs = brain_kwargs(REGISTRY.get("probe.async_slow"), {"token": token}, _ctx())

    async def inner():
        task = asyncio.create_task(entry(**kwargs))
        await asyncio.sleep(0.3)
        task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            return "cancelled"
        except BaseException as exc:  # noqa: BLE001
            return "raised:%s: %s" % (type(exc).__name__, exc)
        return "completed"

    outcome = asyncio.run(inner())
    ok = (outcome == "cancelled") and (token in CLEANUP)
    return ok, "outcome=%s finally_ran=%s" % (outcome, token in CLEANUP)


def c7_deadline():
    entry = async_brain_entry()
    if entry is None:
        return False, "no awaitable brain entry point exposed by the published package to time out"
    token = "TOKEN-DEADLINE"
    CALLS.clear()
    CLEANUP.clear()
    kwargs = brain_kwargs(REGISTRY.get("probe.async_slow"), {"token": token}, _ctx())

    async def inner():
        task = asyncio.ensure_future(entry(**kwargs))
        try:
            await asyncio.wait_for(asyncio.shield(task), timeout=0.3)
        except asyncio.TimeoutError:
            return "timeout"
        except BaseException as exc:  # noqa: BLE001
            return "raised:%s: %s" % (type(exc).__name__, exc)
        finally:
            task.cancel()
        return "completed"

    outcome = asyncio.run(inner())
    ok = (outcome == "timeout") and (token in CLEANUP)
    return ok, "outcome=%s finally_ran=%s" % (outcome, token in CLEANUP)


def c8_normal_failure():
    token = "TOKEN-FAIL"
    CALLS.clear()
    result = resolve(brain_invoke(REGISTRY.get("probe.async_fail"), {"token": token}, _ctx()))
    body = text_of(result)
    ok = ("boom-normal-failure" in body) and ("ASYNC_RESOLVED" not in body) and ("<coroutine object" not in body)
    return ok, "error_text=%s body=%s" % ("boom-normal-failure" in body, body[:150])


def c9_tool_runtime_error():
    token = "TOKEN-RTERR"
    CALLS.clear()
    result = resolve(brain_invoke(REGISTRY.get("probe.async_fail_rt"), {"token": token}, _ctx()))
    body = text_of(result)
    ok = ("boom-tool-runtime-error" in body) and ("ASYNC_RESOLVED" not in body)
    return ok, "error_text=%s body=%s" % ("boom-tool-runtime-error" in body, body[:150])


def c10_permission_neighbour():
    spec_obj = REGISTRY.get("probe.async_fast")
    attempts = [
        ("kwarg", brain_kwargs(spec_obj, {"token": "TOKEN-DENIED"}, _ctx())),
        ("meta", brain_kwargs(spec_obj, {"token": "TOKEN-DENIED"}, _ctx({"tool_allowlist": []}))),
        ("meta2", brain_kwargs(spec_obj, {"token": "TOKEN-DENIED"}, _ctx({"allowed_tools": []}))),
    ]
    seen = []
    for label, kwargs in attempts:
        try:
            body = text_of(brain_entry()(**kwargs))
        except BaseException as exc:  # noqa: BLE001
            seen.append("%s=EXC %s" % (label, type(exc).__name__))
            continue
        seen.append("%s=%s" % (label, body[:60]))
        if ("POLICY_DENIED" in body) or ("not allowed" in body.lower()):
            return True, "permission denial preserved: %s" % body[:150]
    return False, "no permission denial reachable: %s" % " | ".join(seen)[:250]


def main():
    run_check(
        "c0",
        "The installed openminion release reports its published version and its installed import path.",
        c0_artifact,
    )
    if not IMPORTS_OK:
        run_check("c1", "The ordinary brain tool caller awaits a decorated async handler and returns its resolved output with the nonempty arguments preserved.", lambda: (False, "import failed: " + IMPORT_ERR))
        print("DONE")
        return
    run_check(
        "c1",
        "The ordinary brain tool caller awaits a decorated async handler and returns its resolved output with the nonempty arguments preserved.",
        c1_brain_async,
        bug_specific=True,
    )
    run_check(
        "c2",
        "The shared tool-spec execution entry named in the issue returns the resolved output of a decorated async handler instead of a coroutine object.",
        c2_shared_entry,
        bug_specific=True,
    )
    run_check(
        "c3",
        "The ordinary brain tool caller still returns the resolved output of a synchronous handler.",
        c3_sync_regression,
    )
    run_check(
        "c4",
        "A decorated async handler completes through the ordinary brain tool caller when no event loop is running.",
        c4_no_loop,
        bug_specific=True,
    )
    run_check(
        "c5",
        "A decorated async handler completes through the ordinary brain tool caller when an event loop is already running.",
        c5_existing_loop,
        bug_specific=True,
    )
    run_check(
        "c6",
        "Cancelling the brain caller's await interrupts the async handler and runs its finally cleanup.",
        c6_cancel,
        bug_specific=True,
    )
    run_check(
        "c7",
        "An inherited deadline interrupts the brain caller's await and runs the async handler's finally cleanup.",
        c7_deadline,
        bug_specific=True,
    )
    run_check(
        "c8",
        "A normal failure inside an async handler keeps the brain caller's existing error outcome instead of a coroutine object.",
        c8_normal_failure,
        bug_specific=True,
    )
    run_check(
        "c9",
        "A ToolRuntimeError inside an async handler keeps the brain caller's existing error outcome.",
        c9_tool_runtime_error,
        bug_specific=True,
    )
    run_check(
        "c10",
        "The brain caller still refuses a tool that is outside the turn allowlist, leaving the permission neighbour unchanged.",
        c10_permission_neighbour,
    )
    print("DONE")


if __name__ == "__main__":
    main()

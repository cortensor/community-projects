#!/usr/bin/env python3
"""Discovery trial 3: learn exactly how the R_FIX brain caller awaits an async handler
and what cancel/deadline surface RuntimeContext exposes, plus the error-envelope neighbours."""
from __future__ import annotations

import importlib
import inspect
import json
import time


def emit(cid, claim, ok, observed, bug_specific, scope):
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok),
        "observed": str(observed)[:300], "bug_specific": bool(bug_specific), "scope": scope,
    }, ensure_ascii=False), flush=True)


def run(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, observed = fn()
    except BaseException as exc:  # noqa: BLE001
        emit(cid, claim, False, f"{type(exc).__name__}: {exc}"[:300], bug_specific, scope)
        return
    emit(cid, claim, ok, observed, bug_specific, scope)


from openminion.modules.tool.errors import ToolRuntimeError
from openminion.modules.tool.framework import ToolFamilySpec, derive_tool_specs
from openminion.tools import tool


@tool(name="verify.async_runtime_error", idempotent=True)
async def async_runtime_error(a: int, /) -> int:
    raise ToolRuntimeError("async runtime error detail")


@tool(name="verify.async_value_error", idempotent=True)
async def async_value_error(a: int, /) -> int:
    raise ValueError("async value error detail")


def _brain():
    return importlib.import_module("openminion.modules.brain.adapters.tool.results")


def _call(decl, args):
    br = _brain()
    fn = getattr(br, "run_tool_spec")
    params = inspect.signature(fn, eval_str=True).parameters
    specs = list(derive_tool_specs(ToolFamilySpec(module_id="verify", tools=(decl,))))
    name = getattr(decl, "name", "") or ""
    spec = next((s for s in specs if getattr(s, "name", "") == name), specs[0])
    ctx_cls = params["context"].annotation
    kwargs = {
        "spec": spec, "validated_args": dict(args), "context": ctx_cls(),
        "start_time": time.monotonic(), "background_write_authorized": True, "tool_name": name,
    }
    kwargs = {k: v for k, v in kwargs.items() if k in params}
    return fn(**kwargs)


def _text(o):
    try:
        return json.dumps(o, default=repr)
    except Exception:
        return repr(o)


def _has_awaitable(o, d=0):
    if d > 6:
        return False
    if inspect.iscoroutine(o) or inspect.isawaitable(o):
        return True
    if isinstance(o, dict):
        return any(_has_awaitable(v, d + 1) for v in o.values())
    if isinstance(o, (list, tuple, set)):
        return any(_has_awaitable(v, d + 1) for v in o)
    return False


def d_await():
    br = _brain()
    src = inspect.getsource(br).splitlines()
    hits = [f"{i}:{l.strip()}" for i, l in enumerate(src, 1)
            if "run_async_compat" in l or "await " in l]
    sync = importlib.import_module("openminion.modules.runtime.sync")
    rac = getattr(sync, "run_async_compat", None)
    sig = str(inspect.signature(rac)) if rac is not None else "ABSENT"
    out = "SIG(" + sig + ") " + " || ".join(hits[:5])
    return True, out[:280]


def d_ctx():
    cm = importlib.import_module("openminion.modules.tool.runtime.context")
    RC = cm.RuntimeContext
    ps = [p for p in inspect.signature(RC.__init__).parameters if p != "self"]
    fields = []
    for name, f in getattr(RC, "__dataclass_fields__", {}).items():
        fields.append(f"{name}:{getattr(f.type, '__name__', str(f.type))[:18]}")
    txt = "P=" + ",".join(ps) + " F=" + ",".join(fields)
    return True, txt[:280]


def d_err():
    o5 = _call(async_runtime_error.tool_decl, {"a": 1})
    o6 = _call(async_value_error.tool_decl, {"a": 1})
    t5, t6 = _text(o5), _text(o6)
    s5 = o5.get("status") if isinstance(o5, dict) else type(o5).__name__
    s6 = o6.get("status") if isinstance(o6, dict) else type(o6).__name__
    return True, (f"c5 detail={'async runtime error detail' in t5} await={_has_awaitable(o5)} status={s5} | "
                  f"c6 detail={'async value error detail' in t6} await={_has_awaitable(o6)} status={s6}")[:280]


run("d_await", "how the brain caller awaits an async handler", d_await)
run("d_ctx", "RuntimeContext fields incl. cancel/deadline surface", d_ctx)
run("d_err", "brain error-envelope neighbours for async failures", d_err)
print("DONE")

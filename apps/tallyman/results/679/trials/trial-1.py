#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #679.

The issue names the unforced agent loop: two failures of the same
(tool_name, error_code) pair ANYWHERE in a turn ended the turn with
`loop_no_progress`.  The published fix makes the counter count CONSECUTIVE
failures only (a productive batch clears the history).

The probe drives the exact module the issue names:
    openminion.services.agent.execution.unforced.loop.handle_unforced_tool_calls
with a fake runtime_ops (no provider, no network), which is the same entry
point the fix's own test uses.
"""
from __future__ import annotations

import asyncio
import importlib.metadata as importlib_metadata
import inspect
import json
import re
import traceback
from types import SimpleNamespace

G: dict = {}
EXPECTED = "FINAL-ANSWER-679-EXACT"


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    print("CHECK " + json.dumps({
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": str(observed)[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }, ensure_ascii=False), flush=True)


def run_check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, observed = fn()
    except BaseException as exc:  # noqa: BLE001
        tb = traceback.format_exc(limit=8)
        emit(cid, claim, False,
             f"EXC {type(exc).__name__}: {exc} :: {tb.strip()[-250:]}",
             bug_specific, scope)
        return False
    emit(cid, claim, ok, observed, bug_specific, scope)
    return ok


# ---------------------------------------------------------------- helpers
def _guess(name, ann):
    a = ann if isinstance(ann, str) else getattr(ann, "__name__", "")
    al = a.lower()
    if "bool" in al:
        return False
    if "dict" in al or "mapping" in al:
        return {}
    if "list" in al or "sequence" in al or "tuple" in al:
        return []
    if "int" in al:
        return 0
    if "float" in al:
        return 0.0
    if "str" in al:
        return ""
    n = name.lower()
    if n.startswith("has_"):
        return True
    if n in ("ok", "success", "is_ok", "succeeded"):
        return False
    if n in ("results", "tool_results", "security_events", "events", "errors"):
        return []
    if n in ("tool_name", "name", "tool"):
        return "probe.tool"
    if n in ("data", "metadata", "payload", "extra", "raw", "raw_response"):
        return {}
    if n in ("error", "error_code", "error_message", "message"):
        return "probe_error"
    if n in ("id", "call_id", "tool_call_id"):
        return "probe_call"
    if n in ("arguments", "args", "input", "parameters"):
        return {}
    if n in ("text", "content", "answer"):
        return ""
    if n == "role":
        return "user"
    return None


def construct(cls, **desired):
    """Build cls, passing only fields it actually declares."""
    sig = inspect.signature(cls)
    kwargs = {}
    for name, p in sig.parameters.items():
        if name in ("self", "cls"):
            continue
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if name in desired:
            kwargs[name] = desired[name]
        elif p.default is not inspect.Parameter.empty:
            continue
        else:
            kwargs[name] = _guess(name, p.annotation)
    return cls(**kwargs)


class Permissive(SimpleNamespace):
    def __getattr__(self, name):
        if name.startswith("__"):
            raise AttributeError(name)
        if "step" in name.lower():
            return 60
        return None


def make_tool_call(cid, name, n):
    cls = G["ProviderToolCall"]
    params = inspect.signature(cls).parameters
    ann = params["arguments"].annotation if "arguments" in params else ""
    a = ann if isinstance(ann, str) else getattr(ann, "__name__", "")
    args = {"n": n}
    value = json.dumps(args) if ("str" in a.lower() and "dict" not in a.lower()) else args
    tc = construct(cls, id=cid, call_id=cid, name=name, tool_name=name,
                   arguments=value, args=value, input=value)
    try:
        fn = getattr(tc, "function", None)
        if fn is not None and hasattr(fn, "name"):
            fn.name = name
    except Exception:  # noqa: BLE001
        pass
    return tc


def provider_response(calls, text=""):
    return construct(G["ProviderResponse"], text=text, content=text, tool_calls=calls)


def fail_batch(tool_name, code):
    res = construct(G["ToolExecutionResult"], ok=False, tool_name=tool_name,
                    data={"error": {"code": code}}, error=code, error_code=code)
    return construct(G["ToolExecutionBatch"], results=[res], has_success=False)


def ok_batch(tool_name):
    res = construct(G["ToolExecutionResult"], ok=True, tool_name=tool_name,
                    data={"value": 1}, error=None)
    return construct(G["ToolExecutionBatch"], results=[res], has_success=True)


def denied_batch(tool_name, code):
    res = construct(G["ToolExecutionResult"], ok=False, tool_name=tool_name,
                    data={"error": {"code": code}}, error=code, error_code=code)
    return construct(G["ToolExecutionBatch"], results=[res], has_success=False)


class FakeRuntimeOps:
    def __init__(self, batch_for, replies, denied=()):
        self.batch_for = batch_for
        self.replies = list(replies)
        self.denied = set(denied)
        self.executed = []
        self.provider_calls = 0

    async def execute_tool_calls(self, *args, **kwargs):
        calls = args[0] if args else kwargs.get("tool_calls", [])
        name = ""
        if calls:
            tc = calls[0]
            name = str(getattr(tc, "name", "") or getattr(tc, "tool_name", "") or "")
        self.executed.append(name)
        return self.batch_for(name), [], name in self.denied

    def record_self_improvement(self, *args, **kwargs):
        return None

    async def call_provider(self, *args, **kwargs):
        self.provider_calls += 1
        if self.provider_calls > 2000:
            raise RuntimeError("provider call budget exhausted: loop never ended")
        if self.replies:
            nxt = self.replies.pop(0)
            if callable(nxt):
                return nxt(self.provider_calls)
            return nxt
        raise AssertionError("scripted provider replies exhausted")


def make_runner(ops, max_steps=60):
    inbound = Permissive(channel="cli", target="probe", user_id="probe")
    runtime = Permissive(inbound=inbound, user_message=make_message(),
                         max_steps=max_steps, max_steps_limit=max_steps,
                         config=Permissive(max_steps=max_steps),
                         state=Permissive(max_steps=max_steps))
    return Permissive(runtime=runtime, runtime_ops=ops, inbound=inbound,
                      state=runtime.state, max_steps=max_steps,
                      tool_budget_state=Permissive(max_steps=max_steps))


def make_message():
    try:
        return construct(G["Message"], role="user", content="probe request",
                         text="probe request")
    except Exception:  # noqa: BLE001
        return SimpleNamespace(role="user", content="probe request")


def make_deps():
    ExecutorDeps = G["ExecutorDeps"]

    def finalize(response):
        return response

    sig = inspect.signature(ExecutorDeps)
    kwargs = {}
    for name, p in sig.parameters.items():
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if "finalize" in name:
            kwargs[name] = finalize
        elif p.default is not inspect.Parameter.empty:
            continue
        else:
            kwargs[name] = _guess(name, p.annotation)
    return ExecutorDeps(**kwargs)


async def _run(batch_for, replies, initial, denied=(), max_steps=60):
    ops = FakeRuntimeOps(batch_for, replies, denied)
    runner = make_runner(ops, max_steps)
    deps = make_deps()
    fn = G["handle_unforced_tool_calls"]
    sig = inspect.signature(fn)
    kwargs = {}
    for name, p in sig.parameters.items():
        if name == "runner":
            continue
        if p.kind in (p.VAR_POSITIONAL, p.VAR_KEYWORD):
            continue
        if name == "initial_response":
            kwargs[name] = initial
        elif name == "deps":
            kwargs[name] = deps
        elif p.default is not inspect.Parameter.empty:
            continue
        else:
            kwargs[name] = None
    result = await fn(runner, **kwargs)
    return result, ops


def text_of(resp):
    return str(getattr(resp, "text", "") or "")


def no_progress_signals(resp):
    target = G["TERMINATION_REASON_LOOP_NO_PROGRESS"]
    hits = []
    meta = getattr(resp, "metadata", {}) or {}

    def walk(obj, path="meta"):
        if isinstance(obj, dict):
            for k, v in obj.items():
                if isinstance(v, str) and v == target:
                    hits.append(f"{path}.{k}")
                walk(v, f"{path}.{k}")
        elif isinstance(obj, (list, tuple)):
            for i, v in enumerate(obj):
                if isinstance(v, str) and v == target:
                    hits.append(f"{path}[{i}]")
                walk(v, f"{path}[{i}]")
        elif isinstance(obj, str) and obj == target:
            hits.append(path)

    walk(meta)
    if target in text_of(resp):
        hits.append("text")
    if "no_progress" in text_of(resp):
        hits.append("text-substring")
    return hits


def reason_values(resp):
    meta = getattr(resp, "metadata", {}) or {}
    vals = []

    def walk(obj):
        if isinstance(obj, dict):
            for v in obj.values():
                walk(v)
        elif isinstance(obj, (list, tuple)):
            for v in obj:
                walk(v)
        elif isinstance(obj, str):
            vals.append(obj)

    walk(meta)
    return vals


# ---------------------------------------------------------------- checks
def c_ident():
    import openminion  # noqa: F401
    ver = importlib_metadata.version("openminion")
    fn = G["handle_unforced_tool_calls"]
    mod = getattr(fn, "__module__", "")
    code = getattr(fn, "__code__", None)
    path = getattr(code, "co_filename", "?")
    ok = bool(ver) and mod == "openminion.services.agent.execution.unforced.loop"
    return ok, f"openminion=={ver} import={mod}.{fn.__name__} file=...{path[-70:]}"


def c_published_reset():
    fn = G["handle_unforced_tool_calls"]
    path = getattr(getattr(fn, "__code__", None), "co_filename", "")
    src = open(path, encoding="utf-8").read()
    inc = ("failure_counts[failure_signature] = failure_count" in src
           or ".get(failure_signature, 0) + 1" in src)
    reset = ("failure_counts.clear()" in src
             or re.search(r"failure_counts\s*=\s*\{\}", src) is not None)
    return (inc and reset), f"increment={inc} reset_on_progress={reset} file=...{path[-60:]}"


def c_flaky_success():
    batches = {
        "probe.fail_a": fail_batch("probe.flaky", "RATE_LIMITED"),
        "probe.ok_a": ok_batch("probe.flaky"),
        "probe.fail_b": fail_batch("probe.flaky", "RATE_LIMITED"),
        "probe.ok_b": ok_batch("probe.flaky"),
    }
    replies = [
        provider_response([make_tool_call("c2", "probe.ok_a", 2)]),
        provider_response([make_tool_call("c3", "probe.fail_b", 3)]),
        provider_response([make_tool_call("c4", "probe.ok_b", 4)]),
        provider_response([], text=EXPECTED),
    ]
    initial = provider_response([make_tool_call("c1", "probe.fail_a", 1)])
    resp, ops = asyncio.run(_run(lambda n: batches[n], replies, initial))
    txt = text_of(resp)
    sig = no_progress_signals(resp)
    ok = EXPECTED in txt and not sig
    return ok, f"text={txt[:110]!r} no_progress={sig} executed={ops.executed}"


def c_two_consecutive_failures():
    batches = {
        "probe.fail_a": fail_batch("probe.flaky", "RATE_LIMITED"),
        "probe.fail_b": fail_batch("probe.flaky", "RATE_LIMITED"),
    }
    replies = [
        provider_response([make_tool_call("c2", "probe.fail_b", 2)]),
        provider_response([], text=EXPECTED),
    ]
    initial = provider_response([make_tool_call("c1", "probe.fail_a", 1)])
    resp, ops = asyncio.run(_run(lambda n: batches[n], replies, initial))
    txt = text_of(resp)
    sig = no_progress_signals(resp)
    ok = bool(sig) and EXPECTED not in txt
    return ok, f"stopped={bool(sig)} signals={sig} final_answer_reached={EXPECTED in txt} executed={ops.executed}"


def c_denial_neighbor():
    batches = {
        "probe.deny_a": denied_batch("probe.denied.tool", "PERMISSION_DENIED"),
        "probe.deny_b": denied_batch("probe.denied.tool", "PERMISSION_DENIED"),
    }
    replies = [
        provider_response([make_tool_call("c2", "probe.deny_b", 2)]),
        provider_response([], text=EXPECTED),
    ]
    initial = provider_response([make_tool_call("c1", "probe.deny_a", 1)])
    resp, ops = asyncio.run(_run(lambda n: batches[n], replies, initial,
                                 denied=("probe.deny_a", "probe.deny_b")))
    txt = text_of(resp)
    sig = no_progress_signals(resp)
    ok = bool(sig) and EXPECTED not in txt
    return ok, f"denied_stopped={bool(sig)} signals={sig} final_answer_reached={EXPECTED in txt}"


def c_recovery_neighbor():
    batches = {
        "probe.fail_a": fail_batch("probe.flaky", "RATE_LIMITED"),
        "probe.ok_a": ok_batch("probe.flaky"),
    }
    replies = [
        provider_response([make_tool_call("c2", "probe.ok_a", 2)]),
        provider_response([], text=EXPECTED),
    ]
    initial = provider_response([make_tool_call("c1", "probe.fail_a", 1)])
    resp, ops = asyncio.run(_run(lambda n: batches[n], replies, initial))
    txt = text_of(resp)
    sig = no_progress_signals(resp)
    ok = EXPECTED in txt and not sig
    return ok, f"single_failure_recovered={EXPECTED in txt} signals={sig} executed={ops.executed}"


def c_threshold_neighbor():
    th = G["NO_PROGRESS_FAILURE_THRESHOLD"]
    return th == 2, f"NO_PROGRESS_FAILURE_THRESHOLD={th!r} (expected 2)"


def c_step_budget_neighbor():
    def batch_for(name):
        return ok_batch("probe.step.tool")

    def replies(i):
        return provider_response([make_tool_call(f"s{i}", f"probe.step_{i}", i)])

    initial = provider_response([make_tool_call("s0", "probe.step_0", 0)])
    resp, ops = asyncio.run(_run(batch_for, [replies], initial, max_steps=3))
    txt = text_of(resp)
    sig = no_progress_signals(resp)
    vals = reason_values(resp)
    stepish = [v for v in vals if "step" in v.lower()]
    ok = bool(sig) is False and len(ops.executed) <= 64
    return ok, f"executed={len(ops.executed)} no_progress={sig} step_reason={stepish[:2]} text={txt[:60]!r}"


def c_no_auto_retry():
    batches = {
        "probe.fail_a": fail_batch("probe.flaky", "RATE_LIMITED"),
        "probe.ok_a": ok_batch("probe.flaky"),
    }
    replies = [
        provider_response([make_tool_call("c2", "probe.ok_a", 2)]),
        provider_response([], text=EXPECTED),
    ]
    initial = provider_response([make_tool_call("c1", "probe.fail_a", 1)])
    resp, ops = asyncio.run(_run(lambda n: batches[n], replies, initial))
    fail_exec = ops.executed.count("probe.fail_a")
    ok = len(ops.executed) == 2 and fail_exec == 1
    return ok, f"executed={ops.executed} failed_tool_executions={fail_exec} (no automatic retry expected)"


def main():
    import openminion  # noqa: F401
    from openminion.base.types import Message
    from openminion.modules.llm.providers.base import ProviderResponse, ProviderToolCall
    from openminion.modules.tool.base import ToolExecutionResult
    from openminion.modules.tool.registry import ToolExecutionBatch
    from openminion.services.agent.constants import (
        NO_PROGRESS_FAILURE_THRESHOLD,
        TERMINATION_REASON_LOOP_NO_PROGRESS,
    )
    from openminion.services.agent.execution.dependencies import ExecutorDeps
    from openminion.services.agent.execution.unforced.loop import handle_unforced_tool_calls

    G.update({
        "Message": Message,
        "ProviderResponse": ProviderResponse,
        "ProviderToolCall": ProviderToolCall,
        "ToolExecutionResult": ToolExecutionResult,
        "ToolExecutionBatch": ToolExecutionBatch,
        "ExecutorDeps": ExecutorDeps,
        "NO_PROGRESS_FAILURE_THRESHOLD": NO_PROGRESS_FAILURE_THRESHOLD,
        "TERMINATION_REASON_LOOP_NO_PROGRESS": TERMINATION_REASON_LOOP_NO_PROGRESS,
        "handle_unforced_tool_calls": handle_unforced_tool_calls,
    })

    run_check("c1", "The published openminion release exposes the fixed unforced loop entry point (released package/import identity).",
              c_ident)
    run_check("c2", "The published unforced loop resets the failure history after a productive batch, so only consecutive failures count.",
              c_published_reset, bug_specific=True)
    run_check("c3", "A failure/success/failure/success sequence reaches the exact final answer instead of terminating with loop_no_progress.",
              c_flaky_success, bug_specific=True)
    run_check("c4", "Two consecutive failures of the same tool/error signature still stop the turn with loop_no_progress.",
              c_two_consecutive_failures)
    run_check("c5", "Denied tool calls still count as failures: two consecutive same-signature denials still stop the turn.",
              c_denial_neighbor)
    run_check("c6", "A single failure still triggers the recovery path and the turn continues to the final answer.",
              c_recovery_neighbor)
    run_check("c7", "The no-progress threshold constant remains 2 consecutive failures.",
              c_threshold_neighbor)
    run_check("c8", "The step budget still bounds a turn that never returns a final answer, without a no-progress termination.",
              c_step_budget_neighbor)
    run_check("c9", "The published fix introduces no automatic tool retry: a failing tool is executed once per model call.",
              c_no_auto_retry)
    print("DONE")


if __name__ == "__main__":
    try:
        main()
    except BaseException as exc:  # noqa: BLE001
        emit("c0", "Probe harness could not be constructed in this environment.",
             False, f"EXC {type(exc).__name__}: {exc} :: {traceback.format_exc(limit=8)[-250:]}",
             False, "env-missing")
        print("DONE")

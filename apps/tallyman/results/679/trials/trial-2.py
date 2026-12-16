#!/usr/bin/env python3
"""DISCOVERY run (not the final probe): dump the installed openminion API contract."""
from __future__ import annotations

import dataclasses
import inspect
import json
import re
import traceback


def emit(cid, claim, ok, observed):
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok),
        "observed": str(observed)[:300], "bug_specific": False, "scope": "here",
    }, ensure_ascii=False), flush=True)


def dump(base, claim, text):
    text = str(text).replace("\n", " | ")
    if not text.strip():
        emit(base, claim, True, "<empty>")
        return
    n = max(1, (len(text) + 279) // 280)
    for k in range(n):
        emit(f"{base}.{k}", claim, True, text[k * 280:(k + 1) * 280])


def src(obj):
    try:
        return inspect.getsource(obj)
    except Exception as exc:
        return f"<no source {obj!r}: {exc}>"


def sig(obj):
    try:
        return str(inspect.signature(obj))
    except Exception as exc:
        return f"<sig error {exc}>"


def dump_filtered(base, claim, text, pattern, ctx=2):
    lines = text.splitlines()
    keep = set()
    rx = re.compile(pattern)
    for i, l in enumerate(lines):
        if rx.search(l):
            for j in range(max(0, i - ctx), min(len(lines), i + ctx + 1)):
                keep.add(j)
    dump(base, claim, "\n".join(f"{i + 1}:{lines[i]}" for i in sorted(keep)))


def main():
    try:
        from openminion.services.agent.execution.unforced import loop as L
        emit("d1", "loop module members", True,
             ",".join(sorted(n for n in dir(L) if not n.startswith("__"))))
    except Exception:
        emit("d1", "loop module members", False, traceback.format_exc(limit=3))
        return

    for name, base in [("handle_unforced_tool_calls", "d2"), ("_max_steps_for_runner", "d3"),
                       ("_failure_signature", "d4")]:
        obj = getattr(L, name, None)
        if obj is None:
            emit(base, f"loop.{name}", True, "<absent>")
            continue
        dump(base, f"source of loop.{name}", src(obj))
        emit(base + ".sig", f"signature of loop.{name}", True, sig(obj))

    try:
        from openminion.services.agent.execution.unforced import followup as F
        emit("d5", "followup members", True,
             ",".join(sorted(n for n in dir(F) if not n.startswith("__"))))
        dump("d6", "source of followup.LoopState", src(F.LoopState))
        for fn in ("finish_iteration", "_terminal_response"):
            o = getattr(F, fn, None)
            if o is not None:
                dump(f"d7.{fn}", f"source of followup.{fn}", src(o))
                emit(f"d7.{fn}.sig", f"signature of followup.{fn}", True, sig(o))
        dump_filtered("d8", "followup failure_counts region",
                      src(F), r"failure_counts|failure_signature|threshold|no_progress")
    except Exception:
        emit("d6", "followup module", False, traceback.format_exc(limit=3))

    try:
        from openminion.services.agent.execution import dependencies as D
        emit("d9", "dependencies members", True,
             ",".join(sorted(n for n in dir(D) if not n.startswith("__"))))
        dump("d10", "source of ExecutorDeps", src(D.ExecutorDeps))
        emit("d10.sig", "signature of ExecutorDeps", True, sig(D.ExecutorDeps))
    except Exception:
        emit("d10", "ExecutorDeps", False, traceback.format_exc(limit=3))

    try:
        from openminion.modules.tool.base import ToolExecutionResult
        from openminion.modules.tool.registry import ToolExecutionBatch
        from openminion.modules.llm.providers.base import ProviderResponse, ProviderToolCall
        from openminion.base.types import Message, AgentResponse
        parts = []
        for c in (ToolExecutionResult, ToolExecutionBatch, ProviderResponse, ProviderToolCall,
                  Message, AgentResponse):
            dc = ""
            try:
                if dataclasses.is_dataclass(c):
                    dc = "{" + ",".join(f.name for f in dataclasses.fields(c)) + "}"
            except Exception:
                dc = ""
            parts.append(f"{c.__name__}{dc} {sig(c)}")
        emit("d11", "type constructors", True, " ;; ".join(parts))
    except Exception:
        emit("d11", "type constructors", False, traceback.format_exc(limit=3))

    try:
        from openminion.services.agent import constants as C
        names = [n for n in dir(C) if n.isupper()]
        sel = {n: getattr(C, n) for n in names
               if any(k in n for k in ("STEP", "PROGRESS", "LOOP", "BUDGET", "RETRY"))}
        emit("d12", "relevant constants", True, str(sel))
    except Exception:
        emit("d12", "constants", False, traceback.format_exc(limit=3))

    try:
        from openminion.services.agent.execution.unforced import metadata as M
        dump_filtered("d13", "metadata module defs", src(M),
                      r"^def |^class |TERMINATION|reason|no_progress|max_steps")
    except Exception:
        emit("d13", "metadata module", False, traceback.format_exc(limit=3))

    try:
        from openminion.modules.tool.errors import is_per_tool_budget_denial
        dump("d14", "source of is_per_tool_budget_denial", src(is_per_tool_budget_denial))
        emit("d14.sig", "signature of is_per_tool_budget_denial", True, sig(is_per_tool_budget_denial))
    except Exception:
        emit("d14", "is_per_tool_budget_denial", False, traceback.format_exc(limit=3))

    try:
        import importlib.util
        sp = importlib.util.find_spec("tests.services.agent.test_unforced_lane_recovery")
        emit("d15", "tests package available in published wheel", True, f"spec={sp}")
    except Exception as exc:
        emit("d15", "tests package availability", False, str(exc))


main()
print("DONE")

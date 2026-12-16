#!/usr/bin/env python3
"""DISCOVERY run 2: compact API facts (short observed strings)."""
from __future__ import annotations

import ast
import dataclasses
import inspect
import json
import textwrap
import traceback


def emit(cid, claim, obs, ok=True):
    print("CHECK " + json.dumps({
        "id": cid, "claim": claim, "pass": bool(ok),
        "observed": str(obs)[:300], "bug_specific": False, "scope": "here",
    }, ensure_ascii=False), flush=True)


def safe(cid, claim, fn):
    try:
        emit(cid, claim, fn())
    except Exception:
        emit(cid, claim, "ERR " + traceback.format_exc(limit=2).replace("\n", " ")[-220:], False)


from openminion.services.agent.execution.unforced import loop as L
from openminion.services.agent.execution.unforced import followup as F
from openminion.base.types import AgentResponse
from openminion.modules.tool.base import ToolExecutionResult
from openminion.modules.tool.registry import ToolExecutionBatch


def r1():
    tree = ast.parse(textwrap.dedent(inspect.getsource(L.handle_unforced_tool_calls)))
    targets = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            f = node.value.func
            if isinstance(f, ast.Attribute) and isinstance(f.value, ast.Name):
                for t in node.targets:
                    if isinstance(t, ast.Name):
                        targets[id(node.value)] = t.id
    out, seen = [], set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            b = node.func.value
            if isinstance(b, ast.Name):
                x = f"{b.id}.{node.func.attr}->{targets.get(id(node), '?')}"
                if x not in seen:
                    seen.add(x)
                    out.append(x)
    return "calls " + " ".join(out)


def r2():
    parts = []
    for n, p in inspect.signature(L.handle_unforced_tool_calls).parameters.items():
        d = "req" if p.default is inspect.Parameter.empty else repr(p.default)[:18]
        parts.append(f"{n}:{d}")
    return "params " + " ".join(parts)


def r3():
    out = []
    for lbl, c in (("TR", ToolExecutionResult), ("TB", ToolExecutionBatch), ("AR", AgentResponse)):
        if dataclasses.is_dataclass(c):
            out.append(lbl + ":" + ",".join(f.name for f in dataclasses.fields(c)))
        else:
            out.append(lbl + ":" + str(inspect.signature(c))[:70])
    return "types " + " ".join(out)


def r4():
    out = []
    try:
        from openminion.services.agent.execution.dependencies import ExecutorDeps
        ED = ExecutorDeps
    except Exception:
        ED = getattr(F, "ExecutorDeps", None) or getattr(L, "ExecutorDeps", None)
    for lbl, c in (("LS", F.LoopState), ("ED", ED)):
        if c is None:
            out.append(lbl + ":?")
        elif dataclasses.is_dataclass(c):
            out.append(lbl + ":" + ",".join(f.name for f in dataclasses.fields(c)))
        else:
            out.append(lbl + ":" + str(inspect.signature(c))[:60])
    return "state/deps " + " ".join(out)


def r5():
    src = textwrap.dedent(inspect.getsource(L.handle_unforced_tool_calls))
    aw = [l.strip()[:66] for l in src.splitlines() if "await " in l]
    return "await " + " ;; ".join(aw[:4])


def r6():
    src = textwrap.dedent(inspect.getsource(L.handle_unforced_tool_calls))
    hits = [l.strip()[:66] for l in src.splitlines()
            if any(k in l for k in ("failure", "no_progress", "denied", "max_steps"))]
    return "key " + " ;; ".join(hits[:4])


safe("r1", "attribute calls with assignment targets in the loop", r1)
safe("r2", "handle_unforced_tool_calls parameters", r2)
safe("r3", "dataclass fields of result/batch/response types", r3)
safe("r4", "LoopState and ExecutorDeps fields", r4)
safe("r5", "awaited calls inside the loop", r5)
safe("r6", "counter / denial / step-budget lines in the loop", r6)
print("DONE")

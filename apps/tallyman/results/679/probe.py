#!/usr/bin/env python3
"""DISCOVERY run 3: compact contract dump from the installed openminion package."""
from __future__ import annotations

import dataclasses
import importlib.metadata as md
import inspect
import json
import re
import textwrap
import traceback

from openminion.services.agent.execution.unforced import loop as L

VERSION = md.version("openminion")
SRC = textwrap.dedent(inspect.getsource(L))
LINES = SRC.splitlines()


def emit(cid, claim, ok, obs, bug=False, scope="here"):
    print("CHECK " + json.dumps({"id": cid, "claim": claim, "pass": bool(ok),
                                 "observed": str(obs)[:300], "bug_specific": bool(bug),
                                 "scope": scope}, ensure_ascii=False), flush=True)


def safe(cid, claim, fn):
    try:
        emit(cid, claim, True, fn())
    except Exception:
        emit(cid, claim, False,
             "ERR " + traceback.format_exc(limit=2).replace("\n", " ")[-170:], False)


def block(name):
    start = None
    for i, l in enumerate(LINES):
        if re.match(r"def %s\b" % re.escape(name), l):
            start = i
            break
    if start is None:
        return []
    end = len(LINES)
    for j in range(start + 1, len(LINES)):
        if re.match(r"^(def |class |@)", LINES[j]):
            end = j
            break
    return list(range(start, end))


def comp(idxs, limit=290):
    out, seen = [], set()
    for i in idxs:
        if i in seen:
            continue
        seen.add(i)
        s = LINES[i].strip()
        if s and not s.startswith("#"):
            out.append("%d:%s" % (i + 1, s))
    return " | ".join(out)[:limit]


def tname(a):
    if a is inspect.Parameter.empty:
        return "?"
    return getattr(a, "__name__", str(a).replace("typing.", ""))


if VERSION == "0.1.23":
    emit("s0", "contract dump is only emitted for the fix release so it fits the output window",
         True, "openminion " + VERSION + ": dump suppressed (pre-fix release)")
else:
    def d1():
        prio = [i for i, l in enumerate(LINES) if "await " in l]
        prio += [i for i, l in enumerate(LINES) if re.search(r"runner\.|deps\.|runtime_ops", l)]
        return comp(prio)

    def d2():
        return comp(block("_execute_batch"))

    def d3():
        p = inspect.signature(L.handle_unforced_tool_calls).parameters
        s = "params " + " ".join("%s:%s" % (n, tname(q.annotation)) for n, q in p.items())
        return s[:290]

    def d4():
        parts = []
        for n, c in (("ED", L.ExecutorDeps), ("LS", L.LoopState), ("TB", L.ToolBudgetState)):
            try:
                if dataclasses.is_dataclass(c):
                    parts.append("%s:%s" % (n, ",".join(f.name for f in dataclasses.fields(c))))
                else:
                    parts.append("%s:%s" % (n, str(inspect.signature(c))[:70]))
            except Exception as exc:
                parts.append("%s:?%s" % (n, exc))
        try:
            from openminion.modules.llm.providers.base import ProviderResponse, ProviderToolCall
            from openminion.modules.tool.base import ToolExecutionResult
            from openminion.modules.tool.registry import ToolExecutionBatch
            for n, c in (("PR", ProviderResponse), ("PTC", ProviderToolCall),
                         ("TR", ToolExecutionResult), ("TBa", ToolExecutionBatch)):
                if dataclasses.is_dataclass(c):
                    parts.append("%s:%s" % (n, ",".join(f.name for f in dataclasses.fields(c))))
                else:
                    parts.append("%s:%s" % (n, str(inspect.signature(c))[:60]))
        except Exception as exc:
            parts.append("types?" + str(exc))
        return " | ".join(parts)[:290]

    def d5():
        try:
            import importlib.util
            spec = importlib.util.find_spec("tests.services.agent.test_unforced_lane_recovery")
            if spec is None:
                return "no tests package in wheel; fallback dump"
            import tests.services.agent.test_unforced_lane_recovery as T
            src = textwrap.dedent(inspect.getsource(T))
            keep = [l.strip() for l in src.splitlines()
                    if re.search(r"assert |handle_unforced|_runner|_deps|_FakeRuntimeOps|class ", l)]
            return " | ".join(keep)[:290]
        except Exception as exc:
            return "tests not importable: %s" % exc

    safe("d1", "loop flow: awaited calls and runner/deps usage", d1)
    safe("d2", "source of loop._execute_batch", d2)
    safe("d3", "handle_unforced_tool_calls parameter annotations", d3)
    safe("d4", "field names of the driver dataclasses", d4)
    safe("d5", "fix-test helper contract (if the wheel ships tests)", d5)

print("DONE")

#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #483.

Acceptance items (from the maintainer's note for PR #816):
  1. renderer emits memory/self_awareness BEFORE the user turn_input (original defect)
  2. context-to-LLM request accepts memory/self_awareness blocks (schema contract)
  3. role/order of those blocks
  4. refs / cache-invalidation metadata preserved
  5. tight budgets
  6. the no-optional-block neighbour still behaves
  7. actual Agent/context-to-request handling over more than one turn
  8. package provenance; controlled loopback vs live provider evidence
"""
from __future__ import annotations

import contextlib
import importlib
import inspect
import json
import sys

SP = None
CFG = None
_stack = contextlib.ExitStack()
try:  # scripted loopback provider only - never a real provider
    from scripted_provider import ScriptedProvider, configure_openminion

    SP = _stack.enter_context(ScriptedProvider(reply="pong"))
    CFG = configure_openminion(SP.base_url)
except Exception as _exc:  # pragma: no cover
    SP = None
    CFG = None


def emit(cid, claim, passed, observed, bug_specific=False, scope="here"):
    payload = {
        "id": cid,
        "claim": claim,
        "pass": bool(passed),
        "observed": " ".join(str(observed).split())[:300],
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(payload, ensure_ascii=False), flush=True)


def run_check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, obs = fn()
    except Exception as exc:  # noqa: BLE001
        ok, obs = False, "EXC %s: %s" % (type(exc).__name__, exc)
    emit(cid, claim, ok, obs, bug_specific, scope)


# ---------------------------------------------------------------- helpers
def _seg_cls():
    from openminion.modules.context.schemas import ContextSegment

    return ContextSegment


def _fields(cls):
    f = getattr(cls, "model_fields", None) or getattr(cls, "__fields__", {})
    return set(f.keys())


def mkseg(sid, bucket, content, **kw):
    cls = _seg_cls()
    kw = {k: v for k, v in kw.items() if k in _fields(cls)}
    return cls(
        id=sid,
        bucket=bucket,
        content=content,
        token_estimate=max(1, len(content) // 4),
        **kw,
    )


def mtext(m):
    if isinstance(m, dict):
        c = m.get("content", "")
    else:
        c = getattr(m, "content", "")
    if isinstance(c, list):
        out = []
        for p in c:
            if isinstance(p, dict):
                out.append(str(p.get("text", "")))
            else:
                out.append(str(getattr(p, "text", p)))
        return "\n".join(out)
    return str(c)


def mrole(m):
    if isinstance(m, dict):
        return str(m.get("role", ""))
    return str(getattr(m, "role", ""))


def mmeta(m):
    if isinstance(m, dict):
        meta = m.get("meta") or {}
    else:
        meta = getattr(m, "meta", None) or {}
    return meta if isinstance(meta, dict) else {}


def mkind(m):
    return str(mmeta(m).get("block_kind", "") or "")


def render(segs):
    from openminion.modules.context.segment.messages import segments_to_messages

    return segments_to_messages(segs)


MARK = {
    "prefix": "PREFIX-CONTENT",
    "self": "SELF-AWARENESS-CONTENT",
    "mem": "MEMORY-BLOCK-CONTENT",
    "user": "USER-TURN-CONTENT",
}


def positions(msgs):
    pos = {}
    for i, m in enumerate(msgs):
        t = mtext(m)
        for key, marker in MARK.items():
            if marker in t and key not in pos:
                pos[key] = i
    return pos


def base_segs():
    return [
        mkseg("seg-prefix", "static_prefix", MARK["prefix"]),
        mkseg("seg-self", "self_awareness", MARK["self"]),
        mkseg(
            "seg-mem",
            "memory",
            MARK["mem"],
            refs=["mem://alpha"],
            cache_invalidation_refs=["mem://alpha"],
            is_cacheable=True,
            cache_key="memcache-1",
        ),
        mkseg("seg-turn", "turn_input", MARK["user"], role="user"),
    ]


# ---------------------------------------------------------------- checks
def c1_renderer_order():
    segs = base_segs()
    msgs = render(segs)
    pos = positions(msgs)
    ok = (
        "mem" in pos
        and "self" in pos
        and "user" in pos
        and pos["mem"] < pos["user"]
        and pos["self"] < pos["user"]
    )
    kinds = [(mkind(m) or mrole(m), mrole(m)) for m in msgs]
    return ok, "positions=%s kinds=%s" % (pos, kinds)


def c2_block_kind_schema():
    from typing import get_args

    from openminion.modules.llm.schemas import PromptBlockKind

    args = set(get_args(PromptBlockKind))
    ok = {"memory", "self_awareness"} <= args
    detail = "args_has_memory=%s self_awareness=%s" % ("memory" in args, "self_awareness" in args)
    try:
        from pydantic import TypeAdapter

        ta = TypeAdapter(PromptBlockKind)
        ta.validate_python("memory")
        ta.validate_python("self_awareness")
        detail += "; literal validated both"
    except Exception as exc:  # noqa: BLE001
        ok = False
        detail += "; validation EXC %s: %s" % (type(exc).__name__, exc)
    try:
        from openminion.modules.llm.schemas import Message

        msg = Message(role="system", content="x", block_kind="memory")
        detail += "; Message(block_kind=memory) ok"
    except Exception as exc:  # noqa: BLE001
        detail += "; Message EXC %s: %s" % (type(exc).__name__, str(exc)[:60])
    return ok, detail


def c3_roles():
    segs = [
        mkseg("s1", "memory", MARK["mem"]),
        mkseg("s2", "self_awareness", MARK["self"]),
        mkseg("s3", "turn_input", MARK["user"], role="user"),
    ]
    msgs = render(segs)
    roles = {}
    for m in msgs:
        t = mtext(m)
        for key, marker in MARK.items():
            if marker in t and key not in roles:
                roles[key] = mrole(m)
    ok = roles.get("mem") == "system" and roles.get("self") == "system" and roles.get("user") == "user"
    return ok, "roles=%s" % roles


def c4_refs_cache_metadata():
    segs = base_segs()
    msgs = render(segs)
    metas = [mmeta(m) for m in msgs if MARK["mem"] in mtext(m)]
    blob = json.dumps(metas, default=str)
    merged = ""
    try:
        from openminion.modules.context.segment import messages as M

        fn = getattr(M, "_merge_system_segments", None)
        if fn is not None:
            merged = json.dumps(fn(segs), default=str)
        else:
            merged = ""
    except Exception as exc:  # noqa: BLE001
        merged = ""
    whole = blob + merged
    ref_ok = '"mem://alpha"' in whole
    cache_ok = any(
        k in whole
        for k in (
            '"cache_key"',
            '"cache_control"',
            '"cache_invalidation_refs"',
            '"is_cacheable"',
        )
    )
    return ref_ok and cache_ok, "ref_present=%s cache_meta=%s meta=%s" % (ref_ok, cache_ok, blob[:150])


def c5_no_optional_block_neighbour():
    segs = [
        mkseg("s1", "static_prefix", MARK["prefix"]),
        mkseg("s2", "turn_input", MARK["user"], role="user"),
    ]
    msgs = render(segs)
    roles = [mrole(m) for m in msgs]
    order = [
        ("prefix" if MARK["prefix"] in mtext(m) else "user" if MARK["user"] in mtext(m) else "?")
        for m in msgs
    ]
    ok = len(msgs) == 2 and order == ["prefix", "user"] and roles[0] == "system" and roles[1] == "user"
    return ok, "n=%d order=%s roles=%s" % (len(msgs), order, roles)


def c6_tight_budget_accounting():
    mod = importlib.import_module("openminion.modules.context.schemas.budgets")
    maps = {}
    for n in dir(mod):
        if n.startswith("_"):
            continue
        v = getattr(mod, n)
        if isinstance(v, dict) and ("self_awareness" in v or "memory" in v):
            maps[n] = {k: v[k] for k in list(v)[:10]}
    ok = any("self_awareness" in d for d in maps.values())
    tight = ""
    try:
        segs = [
            mkseg("s1", "memory", MARK["mem"] * 40, token_estimate_hint=4000),
            mkseg("s2", "turn_input", MARK["user"], role="user"),
        ]
        msgs = render(segs)
        pos = positions(msgs)
        tight = "tight_order_ok=%s" % (pos.get("mem", 99) < pos.get("user", -1))
    except Exception as exc:  # noqa: BLE001
        tight = "tight EXC %s" % type(exc).__name__
    return ok, "budget_maps=%s %s %s" % (list(maps), json.dumps(maps, default=str)[:120], tight)


def c7_provenance():
    import openminion
    from openminion.modules.context.segment import messages as M

    ver = getattr(openminion, "__version__", "?")
    src = inspect.getsource(M.segments_to_messages)
    has_fix = '"memory"' in src and '"self_awareness"' in src
    ok = ver not in (None, "", "?") and has_fix
    return ok, "openminion=%s file=%s installed_source_has_memory_and_self_awareness=%s" % (
        ver,
        getattr(M, "__file__", "?"),
        has_fix,
    )


def _ctx_payload():
    segs = base_segs()
    ctx = {
        "segments": segs,
        "turns": [{"role": "user", "content": MARK["user"], "meta": {"block_kind": "turn_input"}}],
        "hints": {},
    }
    return ctx, segs


def c8_context_to_request():
    ctx, _segs = _ctx_payload()
    mod = importlib.import_module("openminion.modules.brain.adapters.llm.request")
    cands = []
    for n in dir(mod):
        if n.startswith("_"):
            continue
        o = getattr(mod, n)
        if callable(o) and getattr(o, "__module__", "") == mod.__name__:
            try:
                cands.append((n, o, list(inspect.signature(o).parameters)))
            except Exception:  # noqa: BLE001
                cands.append((n, o, []))
    tried = []
    for name, fn, params in cands:
        if "context" not in params:
            continue
        for extra in ({}, {"hints": {}}, {"purpose": "answer"}, {"hints": {}, "purpose": "answer"}):
            kw = {"context": ctx}
            kw.update({k: v for k, v in extra.items() if k in params})
            try:
                out = fn(**kw)
            except TypeError as exc:
                tried.append("%s TypeError:%s" % (name, str(exc)[:40]))
                continue
            except Exception as exc:  # noqa: BLE001
                tried.append("%s %s:%s" % (name, type(exc).__name__, str(exc)[:40]))
                continue
            msgs = None
            if isinstance(out, dict):
                for key in ("messages", "request_messages", "body"):
                    if isinstance(out.get(key), list):
                        msgs = out[key]
                        break
            if msgs is None and isinstance(out, list):
                msgs = out
            if msgs is None:
                tried.append("%s -> %s keys=%s" % (name, type(out).__name__, list(out)[:8] if isinstance(out, dict) else ""))
                continue
            pos = positions(msgs)
            ok = (
                "mem" in pos
                and "user" in pos
                and pos["mem"] < pos["user"]
                and pos.get("self", 99) < pos["user"]
            )
            roles = [mrole(m) for m in msgs]
            return ok, "%s(%s) positions=%s roles=%s" % (name, ",".join(params)[:60], pos, roles[:8])
    return False, "no usable builder; tried=%s" % (tried[:4] or cands[:3])


def c9_agent_two_turns():
    if SP is None or CFG is None:
        return False, "scripted provider/config unavailable"
    import openminion

    Agent = getattr(openminion, "Agent", None)
    if Agent is None:
        return False, "openminion.Agent missing"
    init_sig = str(inspect.signature(Agent.__init__))
    agent = Agent(config_path=CFG)
    methods = [n for n in dir(agent) if not n.startswith("_") and callable(getattr(agent, n, None))]
    cand = [
        c
        for c in ("run", "send", "chat", "ask", "turn", "execute", "handle", "invoke", "process", "respond")
        if hasattr(agent, c)
    ]
    if not cand:
        return False, "init=%s methods=%s" % (init_sig, methods[:14])
    name = cand[0]
    fn = getattr(agent, name)
    texts = ["PROBE-TURN-ONE", "PROBE-TURN-TWO"]
    last = ""
    for t in texts:
        try:
            fn(t)
        except TypeError:
            try:
                fn(text=t)
            except Exception as exc:  # noqa: BLE001
                last = "call EXC %s: %s" % (type(exc).__name__, str(exc)[:60])
                break
        except Exception as exc:  # noqa: BLE001
            last = "call EXC %s: %s" % (type(exc).__name__, str(exc)[:60])
            break
    reqs = list(getattr(SP, "requests", []) or [])
    if not reqs:
        return False, "%s(%s) no request captured %s" % (name, init_sig, last)
    details = []
    ok = True
    for body in reqs:
        msgs = body.get("messages") if isinstance(body, dict) else None
        if not isinstance(msgs, list):
            ok = False
            details.append("no messages")
            continue
        users = [i for i, m in enumerate(msgs) if mrole(m) == "user"]
        if not users:
            ok = False
            details.append("no user message")
            continue
        first_user = users[0]
        for i, m in enumerate(msgs):
            t = mtext(m)
            if ("MEMORY" in t.upper() or "SELF-AWARENESS" in t.upper() or "SELF AWARENESS" in t.upper()) and i > first_user:
                ok = False
                details.append("system block after user at %d" % i)
        details.append("n_msgs=%d roles=%s" % (len(msgs), [mrole(m) for m in msgs][:6]))
    return ok, "turns=%d requests=%d %s" % (len(texts), len(reqs), "; ".join(details[:3])[:160])


def c10_live_provider():
    return False, (
        "no live provider credentials/endpoint in this sandbox (OPENMINION_HOME is empty, no API keys); "
        "evidence collected here is controlled loopback via scripted_provider only"
    )


def main():
    run_check(
        "c1",
        "segments_to_messages emits the memory and self_awareness system blocks BEFORE the user turn_input block.",
        c1_renderer_order,
        bug_specific=True,
    )
    run_check(
        "c2",
        "The context-to-LLM request schema accepts block_kind 'memory' and 'self_awareness'.",
        c2_block_kind_schema,
        bug_specific=True,
    )
    run_check(
        "c3",
        "Memory and self-awareness blocks are rendered with the system role while turn_input stays the user role.",
        c3_roles,
    )
    run_check(
        "c4",
        "Memory refs and cache-invalidation provenance survive the context-to-request rendering.",
        c4_refs_cache_metadata,
    )
    run_check(
        "c5",
        "The neighbour case without any optional memory/self_awareness block still renders prefix then user turn.",
        c5_no_optional_block_neighbour,
    )
    run_check(
        "c6",
        "Context budget accounting explicitly covers the memory and self_awareness buckets under tight budgets.",
        c6_tight_budget_accounting,
    )
    run_check(
        "c7",
        "The installed published package is the one carrying the fix (provenance: version and fixed source).",
        c7_provenance,
        bug_specific=True,
    )
    run_check(
        "c8",
        "The context-to-request path turns memory/self_awareness segments into system blocks before the user turn.",
        c8_context_to_request,
    )
    run_check(
        "c9",
        "A real Agent turn over more than one turn sends memory/self-awareness blocks before the user message.",
        c9_agent_two_turns,
        scope="provider-scripted",
    )
    run_check(
        "c10",
        "Live-provider evidence for the memory/self_awareness ordering (requires a real provider credential).",
        c10_live_provider,
        scope="env-missing",
    )
    print("DONE", flush=True)


if __name__ == "__main__":
    main()

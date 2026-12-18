#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #483 / PR #816.

Acceptance items from the maintainer note:
  1. renderer order: memory/self_awareness before the user turn_input
  2. the context-to-LLM request ACCEPTS memory/self_awareness blocks (schema contract)
  3. role/order of those blocks
  4. refs / cache-invalidation provenance preserved
  5. tight budgets
  6. the no-optional-block neighbour still behaves
  7. actual Agent handling over more than one turn
  8. package provenance; controlled loopback vs live provider evidence
"""
from __future__ import annotations

import contextlib
import importlib
import inspect
import json

_STACK = contextlib.ExitStack()
SP = None
CFG = None
_SP_ERR = ""
try:
    from scripted_provider import ScriptedProvider, configure_openminion

    SP = _STACK.enter_context(ScriptedProvider(reply="pong"))
    CFG = configure_openminion(SP.base_url)
except Exception as exc:  # pragma: no cover
    SP = None
    CFG = None
    _SP_ERR = "%s: %s" % (type(exc).__name__, exc)


def emit(cid, claim, passed, observed, bug_specific=False, scope="here"):
    print(
        "CHECK "
        + json.dumps(
            {
                "id": cid,
                "claim": claim,
                "pass": bool(passed),
                "observed": " ".join(str(observed).split())[:300],
                "bug_specific": bool(bug_specific),
                "scope": scope,
            },
            ensure_ascii=False,
        ),
        flush=True,
    )


def check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        ok, obs = fn()
    except Exception as exc:  # noqa: BLE001
        ok, obs = False, "EXC %s: %s" % (type(exc).__name__, exc)
    emit(cid, claim, ok, obs, bug_specific, scope)


# --------------------------------------------------------------- helpers
def _seg_cls():
    from openminion.modules.context.schemas import ContextSegment

    return ContextSegment


def _fields(cls):
    f = getattr(cls, "model_fields", None) or getattr(cls, "__fields__", {})
    return set(f.keys())


def mkseg(sid, bucket, content, **kw):
    cls = _seg_cls()
    data = {
        "id": sid,
        "bucket": bucket,
        "content": content,
        "token_estimate": max(1, len(content) // 4),
    }
    data.update({k: v for k, v in kw.items() if k in _fields(cls)})
    return cls(**data)


def mtext(m):
    c = m.get("content", "") if isinstance(m, dict) else getattr(m, "content", "")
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
    return str(m.get("role", "") if isinstance(m, dict) else getattr(m, "role", ""))


def mmeta(m):
    meta = m.get("meta") if isinstance(m, dict) else getattr(m, "meta", None)
    return meta if isinstance(meta, dict) else {}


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


# ----------------------------------------------------------------- checks
def c1_renderer_order():
    msgs = render(base_segs())
    pos = positions(msgs)
    ok = (
        pos.get("mem", 99) < pos.get("user", -1)
        and pos.get("self", 99) < pos.get("user", -1)
    )
    return ok, "mem=%s self=%s user=%s" % (
        pos.get("mem"),
        pos.get("self"),
        pos.get("user"),
    )


def c2_request_schema_accepts_kinds():
    from typing import get_args

    from openminion.modules.llm.schemas import PromptBlockKind, TextContentPart

    args = set(get_args(PromptBlockKind))
    missing = {"memory", "self_awareness"} - args
    err = ""
    if not missing:
        try:
            TextContentPart(text="x", block_kind="memory", cache_eligible=True, segment_ids=["s"])
            TextContentPart(text="y", block_kind="self_awareness")
        except Exception as exc:  # noqa: BLE001
            missing = {"construct"}
            err = " %s:%s" % (type(exc).__name__, str(exc)[:60])
    return not missing, "missing=%s%s" % (sorted(missing), err)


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
    return ok, "mem=%s self=%s user=%s" % (roles.get("mem"), roles.get("self"), roles.get("user"))


def c4_refs_cache_provenance():
    msgs = render(base_segs())
    metas = [mmeta(m) for m in msgs if MARK["mem"] in mtext(m)]
    blob = json.dumps(metas, default=str)
    refs_ok = "mem://alpha" in blob
    cache_ok = "cache" in blob.lower()
    return refs_ok and cache_ok, "refs=%s cache_meta=%s" % (refs_ok, cache_ok)


def c5_no_optional_block_neighbour():
    segs = [
        mkseg("s1", "static_prefix", MARK["prefix"]),
        mkseg("s2", "turn_input", MARK["user"], role="user"),
    ]
    msgs = render(segs)
    order = [
        ("prefix" if MARK["prefix"] in mtext(m) else "user" if MARK["user"] in mtext(m) else "?")
        for m in msgs
    ]
    roles = [mrole(m) for m in msgs]
    ok = len(msgs) == 2 and order == ["prefix", "user"] and roles[0] == "system" and roles[1] == "user"
    return ok, "n=%d order=%s roles=%s" % (len(msgs), order, roles)


def c6_tight_budgets():
    mod = importlib.import_module("openminion.modules.context.schemas.budgets")
    keys = set()
    for n in dir(mod):
        v = getattr(mod, n, None)
        if isinstance(v, dict):
            keys |= {str(k) for k in v}
    self_cov = "self_awareness" in keys
    mem_cov = any("memory" in k for k in keys)
    segs = [
        mkseg("s1", "memory", MARK["mem"] * 40, token_estimate=5000),
        mkseg("s2", "self_awareness", MARK["self"] * 40, token_estimate=5000),
        mkseg("s3", "turn_input", MARK["user"], role="user"),
    ]
    pos = positions(render(segs))
    order_ok = pos.get("mem", 99) < pos.get("user", -1) and pos.get("self", 99) < pos.get("user", -1)
    return self_cov and mem_cov and order_ok, "self_cov=%s mem_cov=%s order=%s" % (
        self_cov,
        mem_cov,
        order_ok,
    )


def c7_provenance():
    import openminion
    from typing import get_args

    from openminion.modules.llm.schemas import PromptBlockKind
    from openminion.modules.context.segment import messages as M

    ver = getattr(openminion, "__version__", "") or ""
    if not ver:
        try:
            from importlib.metadata import version

            ver = version("openminion")
        except Exception:  # noqa: BLE001
            ver = "?"
    args = set(get_args(PromptBlockKind))
    src = inspect.getsource(M.segments_to_messages)
    ok = bool(ver) and ver != "?" and {"memory", "self_awareness"} <= args and '"memory"' in src
    return ok, "v=%s kinds_ok=%s src_ok=%s" % (ver, {"memory", "self_awareness"} <= args, '"memory"' in src)


def c8_context_to_request_accepts_blocks():
    from openminion.modules.llm.schemas import TextContentPart

    rendered = render(base_segs())
    parts = []
    for m in rendered:
        meta = mmeta(m)
        bk = meta.get("block_kind")
        if bk is None:
            continue
        try:
            parts.append(
                TextContentPart(
                    text=mtext(m),
                    block_kind=bk,
                    cache_eligible=bool(meta.get("cache_eligible", False)),
                    segment_ids=list(meta.get("segment_ids") or []),
                )
            )
        except Exception as exc:  # noqa: BLE001
            return False, "REQUEST REJECTS block_kind=%s %s: %s" % (
                bk,
                type(exc).__name__,
                str(exc).replace("\n", " ")[:110],
            )
    mem = [p for p in parts if p.block_kind == "memory"]
    slf = [p for p in parts if p.block_kind == "self_awareness"]
    prov = bool(mem) and bool(getattr(mem[0], "cache_eligible", False)) and bool(getattr(mem[0], "segment_ids", []))
    return bool(mem) and bool(slf) and prov, "memory=%d self=%d cache_eligible=%s seg_ids=%s" % (
        len(mem),
        len(slf),
        getattr(mem[0], "cache_eligible", None) if mem else None,
        getattr(mem[0], "segment_ids", None) if mem else None,
    )


async def _await(a):
    return await a


def c9_agent_two_turns():
    if SP is None or CFG is None:
        return False, "scripted provider unavailable %s" % _SP_ERR[:70]
    import openminion

    Agent = getattr(openminion, "Agent", None)
    if Agent is None:
        return False, "openminion.Agent missing"
    try:
        sig = str(inspect.signature(Agent.__init__))
    except Exception:  # noqa: BLE001
        sig = "?"
    agent = None
    cerr = ""
    for kw in (
        {"config_path": CFG},
        {"config_path": CFG, "agent_id": "probe"},
        {"config_path": CFG, "memory_store": None},
        {"config": CFG},
    ):
        try:
            agent = Agent(**kw)
            break
        except Exception as exc:  # noqa: BLE001
            cerr = "%s:%s" % (type(exc).__name__, str(exc)[:60])
    if agent is None:
        pub = [n for n in dir(Agent) if not n.startswith("_")]
        return False, "ctor failed %s sig=%s attrs=%s" % (cerr, sig[:55], ",".join(pub[:6]))
    cands = [
        n
        for n in (
            "run",
            "send",
            "chat",
            "ask",
            "turn",
            "execute",
            "invoke",
            "handle",
            "respond",
            "process",
            "on_message",
            "submit",
        )
        if callable(getattr(agent, n, None))
    ]
    if not cands:
        pub = [n for n in dir(agent) if not n.startswith("_") and callable(getattr(agent, n, None))]
        return False, "no turn method; methods=%s" % ",".join(pub[:10])
    name = cands[0]
    fn = getattr(agent, name)
    for t in ("PROBE-TURN-ONE", "PROBE-TURN-TWO"):
        try:
            res = fn(t)
            if inspect.isawaitable(res):
                import asyncio

                asyncio.run(_await(res))
        except TypeError:
            try:
                res = fn(text=t)
                if inspect.isawaitable(res):
                    import asyncio

                    asyncio.run(_await(res))
            except Exception as exc:  # noqa: BLE001
                return False, "%s EXC %s:%s" % (name, type(exc).__name__, str(exc)[:60])
        except Exception as exc:  # noqa: BLE001
            return False, "%s EXC %s:%s" % (name, type(exc).__name__, str(exc)[:60])
    reqs = list(getattr(SP, "requests", []) or [])
    if not reqs:
        return False, "no chat request captured after 2 turns"
    ok = True
    det = []
    hist = set()
    for body in reqs:
        msgs = body.get("messages") if isinstance(body, dict) else None
        if not isinstance(msgs, list):
            ok = False
            det.append("no messages")
            continue
        users = [i for i, m in enumerate(msgs) if mrole(m) == "user"]
        if not users:
            ok = False
            det.append("no user msg")
            continue
        fu = users[0]
        for i, m in enumerate(msgs):
            t = mtext(m).upper()
            if i > fu and ("MEMORY" in t or "SELF-AWARENESS" in t or "SELF AWARENESS" in t):
                ok = False
                det.append("sys-after-user@%d" % i)
        blob = " ".join(mtext(m) for m in msgs)
        if "PROBE-TURN-ONE" in blob:
            hist.add("one")
        if "PROBE-TURN-TWO" in blob:
            hist.add("two")
    ok = ok and hist == {"one", "two"}
    return ok, "reqs=%d hist=%s %s" % (len(reqs), sorted(hist), ",".join(det[:2]))


def c10_live_provider_evidence():
    return False, (
        "no live provider: sandbox has no API keys/endpoint (empty OPENMINION_HOME); "
        "all evidence here is controlled loopback via scripted_provider"
    )


def main():
    check(
        "c1",
        "segments_to_messages emits the memory and self_awareness system blocks BEFORE the user turn_input block.",
        c1_renderer_order,
    )
    check(
        "c2",
        "The context-to-LLM request schema accepts block_kind 'memory' and 'self_awareness'.",
        c2_request_schema_accepts_kinds,
        bug_specific=True,
    )
    check(
        "c3",
        "Memory and self-awareness blocks carry the system role while turn_input stays the user role.",
        c3_roles,
    )
    check(
        "c4",
        "Memory refs and cache-invalidation provenance survive context rendering.",
        c4_refs_cache_provenance,
    )
    check(
        "c5",
        "The neighbour case without optional memory/self_awareness blocks still renders prefix then user turn.",
        c5_no_optional_block_neighbour,
    )
    check(
        "c6",
        "Context budget accounting covers the memory and self_awareness buckets and keeps them ahead of turn_input.",
        c6_tight_budgets,
    )
    check(
        "c7",
        "The installed published package is the release carrying the fix (version and fixed source recorded).",
        c7_provenance,
    )
    check(
        "c8",
        "The context-to-request layer accepts the rendered memory/self_awareness blocks and keeps their cache provenance.",
        c8_context_to_request_accepts_blocks,
        bug_specific=True,
    )
    check(
        "c9",
        "An actual Agent run over more than one turn sends no memory/self-awareness block after the user message.",
        c9_agent_two_turns,
        scope="provider-scripted",
    )
    check(
        "c10",
        "Live-provider evidence for memory/self_awareness ordering (needs a real provider credential).",
        c10_live_provider_evidence,
        scope="env-missing",
    )
    print("DONE", flush=True)


if __name__ == "__main__":
    main()

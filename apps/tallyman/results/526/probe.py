#!/usr/bin/env python3
"""Release-acceptance probe for openminion issue #526.

Issue #526: examples/sdk/delegation.py --mode handoff always ends at a policy
confirmation, and Handoff has no way to declare the handoff's risk.

The probe measures the published package only (installed openminion release):
  * release identity / digest and presence of the fixed example artifact,
  * unchanged approval scope for the handoff tool (policy decision),
  * the refusal evidence (repeated handoff, unrelated tool),
  * the denial path: denial output without pause/waiting-thread guidance and
    no target execution,
  * the ordinary-answer path: the answer comes back unchanged with zero
    approval callbacks and zero target runs.
"""
from __future__ import annotations

import contextlib
import dataclasses
import hashlib
import importlib.metadata as md
import inspect
import json
import subprocess
import sys
import tempfile
import time
from pathlib import Path

START = time.time()


def emit(cid, claim, ok, observed, bug_specific=False, scope="here"):
    obs = " ".join(str(observed).split())[:300]
    rec = {
        "id": cid,
        "claim": claim,
        "pass": bool(ok),
        "observed": obs,
        "bug_specific": bool(bug_specific),
        "scope": scope,
    }
    print("CHECK " + json.dumps(rec, ensure_ascii=False), flush=True)


def check(cid, claim, fn, bug_specific=False, scope="here"):
    try:
        out = fn()
        if isinstance(out, tuple):
            ok = bool(out[0])
            obs = out[1]
            sc = out[2] if len(out) > 2 else scope
        else:
            ok, obs, sc = bool(out), "", scope
    except Exception as exc:
        ok = False
        obs = "EXC %s: %s" % (type(exc).__name__, exc)
        sc = scope
    emit(cid, claim, ok, obs, bug_specific, sc)


PLAIN_ANSWER = "PLAIN-ANSWER-UNCHANGED"
TOOL_CALLS_LEFT = [1]
SP = None
CFG = None


def _reply(request_body):
    """Scripted provider reply: one tool call, then a plain answer."""
    texts = []
    for m in (request_body.get("messages") or []):
        if isinstance(m, dict):
            c = m.get("content")
            if isinstance(c, str):
                texts.append(c)
            elif isinstance(c, list):
                texts.append(json.dumps(c))
    joined = " ".join(texts)
    if "SCENARIO_TOOL_CALL" in joined and TOOL_CALLS_LEFT[0] > 0:
        TOOL_CALLS_LEFT[0] -= 1
        names = []
        for t in (request_body.get("tools") or []):
            if isinstance(t, dict):
                fnm = (t.get("function") or {}).get("name")
                if fnm:
                    names.append(fnm)
        name = next(
            (n for n in names if "transfer" in n.lower() or "delegate" in n.lower()),
            None,
        )
        if name is None:
            name = names[0] if names else "transfer_to_researcher"
        return {
            "role": "assistant",
            "content": None,
            "tool_calls": [
                {
                    "id": "call_1",
                    "type": "function",
                    "function": {"name": name, "arguments": json.dumps({"message": "hi"})},
                }
            ],
        }
    return PLAIN_ANSWER


class _Peer:
    """Stand-in for the delegated researcher; counts executions."""

    name = "researcher"
    instructions = "Research one bounded question."
    agent_id = "researcher"

    def __init__(self, counter):
        self._counter = counter

    def run(self, message):
        self._counter[0] += 1
        return "PEER-RESULT"


def _collect_tools(spec, registry):
    found = []
    for src in (spec, registry):
        for attr in ("tools", "tool_decls", "decls", "functions", "entries", "_tools", "_decls"):
            val = getattr(src, attr, None)
            if isinstance(val, (list, tuple)):
                found.extend(list(val))
            elif isinstance(val, dict):
                found.extend(list(val.values()))
    return found


def _build_agent(handoff, cb):
    import openminion
    from openminion.api.handoff import build_delegate_family_spec
    from openminion.modules.tool.framework import build_registrar
    from openminion.modules.tool.registry import ToolRegistry

    spec = build_delegate_family_spec([handoff])
    registry = ToolRegistry()
    build_registrar(spec).register(registry)
    tools = _collect_tools(spec, registry)
    params = set(inspect.signature(openminion.Agent.__init__).parameters)
    base = {"config_path": CFG, "instructions": "Orchestrator agent."}
    if "approval_callback" in params:
        base["approval_callback"] = cb
    variants = []
    if "handoffs" in params:
        variants.append(dict(base, handoffs=[handoff]))
    if "tools" in params and tools:
        variants.append(dict(base, tools=tools))
    if "handoffs" in params and "tools" in params and tools:
        variants.append(dict(base, handoffs=[handoff], tools=tools))
    if "tool_registry" in params:
        variants.append(dict(base, tool_registry=registry))
    variants.append(dict(base))
    last = None
    for kwargs in variants:
        try:
            agent = openminion.Agent(**kwargs)
            return agent, kwargs, tools, spec, registry
        except Exception as exc:  # try the next wiring
            last = exc
    raise RuntimeError("Agent construction failed for all variants; last=%r" % (last,))


def _agent_turn(agent, prompt):
    last = None
    for name in ("run", "run_turn", "ask", "send", "chat", "complete", "invoke"):
        fn = getattr(agent, name, None)
        if not callable(fn):
            continue
        try:
            return fn(prompt)
        except TypeError as exc:
            last = exc
            continue
    raise RuntimeError("no usable Agent turn method; last=%r" % (last,))


def _result_text(result):
    if result is None:
        return ""
    if isinstance(result, str):
        return result
    for attr in ("text", "output", "content", "answer"):
        val = getattr(result, attr, None)
        if isinstance(val, str):
            return val
    return str(result)


PAUSE_MARKERS = ("pause", "paused", "resume", "waiting", "wait for", "keep the thread")
DENY_MARKERS = ("deni", "refus", "reject", "not approved", "blocked", "denied")


def _text_has(text, markers):
    low = text.lower()
    return any(m in low for m in markers)


# --------------------------------------------------------------------------
# offline / installed-package checks
# --------------------------------------------------------------------------
def c_pkg_evidence():
    dist = md.distribution("openminion")
    files = [str(f) for f in (dist.files or [])]
    record = dist.read_text("RECORD") or ""
    digest = hashlib.sha256(record.encode("utf-8")).hexdigest()
    return True, "version=%s RECORD_sha256=%s files=%d" % (dist.version, digest[:16], len(files))


def c_example_shipped():
    dist = md.distribution("openminion")
    files = [str(f).replace("\\", "/") for f in (dist.files or [])]
    hits = [f for f in files if f.endswith("examples/sdk/delegation.py")]
    near = [f for f in files if "delegation" in f.lower()]
    return bool(hits), "examples/sdk/delegation.py shipped=%s; delegation files in dist=%s" % (
        bool(hits),
        near[:4],
    )


def c_api_surface():
    import openminion
    from openminion import Handoff
    from openminion.api.handoff import build_delegate_family_spec

    params = list(inspect.signature(openminion.Agent.__init__).parameters)
    spec = build_delegate_family_spec([Handoff(target=_Peer([0]))])
    attrs = [a for a in dir(spec) if not a.startswith("_")][:12]
    return True, "Agent params=%s; spec=%s attrs=%s" % (
        params[:14],
        type(spec).__name__,
        attrs,
    )


def _policy_service(handoff):
    from openminion.base.config import OpenMinionConfig
    from openminion.modules.policy.runtime.action_policy import build_action_policy_service
    from openminion.api.handoff import build_delegate_family_spec
    from openminion.modules.tool.framework import build_registrar
    from openminion.modules.tool.registry import ToolRegistry

    registry = ToolRegistry()
    build_registrar(build_delegate_family_spec([handoff])).register(registry)
    tmp = tempfile.TemporaryDirectory()
    service = build_action_policy_service(
        config=OpenMinionConfig(), tool_registry=registry, data_root=Path(tmp.name)
    )
    return service, tmp


def c_policy_scope():
    service, tmp = _policy_service(Handoff(target=_Peer([0])))
    try:
        res = service.check(
            {"tool": "transfer_to_researcher", "method": "default", "args": {"message": "hi"}},
            {},
        )
        out = (res.decision, res.reason_code, res.risk.risk_class, res.risk.reversibility)
    finally:
        service.close()
        tmp.cleanup()
    ok = out[0] == "REQUIRE_CONFIRM" and out[1] == "UNKNOWN_REVERSIBILITY"
    return ok, "handoff policy under default config = %s (approval scope unchanged: handoff still confirms)" % (out,)


def c_handoff_fields():
    from openminion import Handoff

    fields = [f.name for f in dataclasses.fields(Handoff)]
    riskish = [f for f in fields if any(k in f.lower() for k in ("risk", "reversib", "side_effect", "scope"))]
    return (not riskish), "Handoff fields=%s; caller-declared risk field present=%s" % (
        fields,
        bool(riskish),
    )


def c_refusals():
    service, tmp = _policy_service(Handoff(target=_Peer([0])))
    try:
        first = service.check(
            {"tool": "transfer_to_researcher", "method": "default", "args": {"message": "hi"}},
            {},
        )
        second = service.check(
            {"tool": "transfer_to_researcher", "method": "default", "args": {"message": "hi"}},
            {},
        )
        try:
            other = service.check(
                {"tool": "shell", "method": "default", "args": {"command": "ls"}}, {}
            )
            other_s = "%s" % (other.decision,)
        except Exception as exc:
            other_s = "raised %s" % type(exc).__name__
    finally:
        service.close()
        tmp.cleanup()
    ok = first.decision != "ALLOW" and second.decision != "ALLOW" and other_s != "ALLOW"
    return ok, "handoff=%s repeated=%s unrelated_tool=%s (none auto-approved)" % (
        first.decision,
        second.decision,
        other_s,
    )


def c_cli():
    proc = subprocess.run(
        [sys.executable, "-m", "openminion", "--help"],
        capture_output=True,
        text=True,
        timeout=60,
    )
    out = (proc.stdout or "") + (proc.stderr or "")
    return proc.returncode == 0, "python -m openminion --help rc=%s; mentions delegat=%s" % (
        proc.returncode,
        "delegat" in out.lower(),
    )


# --------------------------------------------------------------------------
# model-backed checks (scripted provider, never a real provider)
# --------------------------------------------------------------------------
def _run_scenario(choice, tool_call):
    counter = [0]
    calls = []

    def cb(tool_name, args, approval_id=None):
        calls.append(tool_name)
        return choice

    handoff = Handoff(target=_Peer(counter), name="researcher")
    agent, kwargs, tools, spec, registry = _build_agent(handoff, cb)
    prompt = "SCENARIO_TOOL_CALL delegate to the researcher" if tool_call else "SCENARIO_PLAIN answer"
    text = ""
    error = ""
    try:
        result = _agent_turn(agent, prompt)
        text = _result_text(result)
    except Exception as exc:
        error = "%s: %s" % (type(exc).__name__, exc)
        text = error
    return {
        "text": text,
        "error": error,
        "callbacks": list(calls),
        "target_runs": counter[0],
        "kwargs": sorted(kwargs),
        "tools": [type(t).__name__ for t in tools][:4],
    }


def c_denial_path():
    out = _run_scenario("deny", tool_call=True)
    text = out["text"]
    has_pause = _text_has(text, PAUSE_MARKERS)
    is_denial = _text_has(text, DENY_MARKERS)
    ok = is_denial and not has_pause and out["target_runs"] == 0
    return ok, "denied output=%r pause_guidance=%s target_runs=%d callbacks=%d err=%s" % (
        text[:120],
        has_pause,
        out["target_runs"],
        len(out["callbacks"]),
        out["error"][:60],
    )


def c_plain_answer():
    out = _run_scenario("allow_once", tool_call=False)
    text = out["text"]
    unchanged = PLAIN_ANSWER in text
    ok = unchanged and not out["callbacks"] and out["target_runs"] == 0
    return ok, "plain answer unchanged=%s callbacks=%d target_runs=%d text=%r err=%s" % (
        unchanged,
        len(out["callbacks"]),
        out["target_runs"],
        text[:100],
        out["error"][:60],
    )


def main():
    global SP, CFG
    from scripted_provider import ScriptedProvider, configure_openminion

    with contextlib.ExitStack() as stack:
        SP = stack.enter_context(ScriptedProvider(reply=_reply))
        CFG = configure_openminion(SP.base_url)

        check(
            "c1",
            "The installed openminion release under test is identified with its package digest.",
            c_pkg_evidence,
        )
        check(
            "c2",
            "The published release ships the delegation example named in the issue so the fixed handoff-approval printing path can be exercised.",
            c_example_shipped,
            bug_specific=True,
        )
        check("c3", "The public Agent/Handoff API surface of the release is inspectable.", c_api_surface)
        check(
            "c4",
            "Approval scope for the handoff is unchanged in this release: under the default policy the handoff tool still requires confirmation with unknown reversibility.",
            c_policy_scope,
        )
        check(
            "c5",
            "Handoff exposes the caller-declared risk surface of this release (no risk field means the handoff risk still cannot be declared).",
            c_handoff_fields,
        )
        check(
            "c6",
            "Repeated handoff and unrelated-tool requests are not auto-approved by the default policy.",
            c_refusals,
        )
        check("c7", "The installed package exposes a working CLI surface.", c_cli)
        check(
            "c8",
            "When the handoff confirmation is denied, the result output is a denial without pause/waiting-thread guidance and the delegated target is never executed.",
            c_denial_path,
            bug_specific=True,
            scope="provider-scripted",
        )
        check(
            "c9",
            "An ordinary answer with no confirmation is returned unchanged with zero approval callbacks and zero target runs.",
            c_plain_answer,
            scope="provider-scripted",
        )

    print("DONE", flush=True)


if __name__ == "__main__":
    main()

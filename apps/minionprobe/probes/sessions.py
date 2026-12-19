"""Session & memory probes: continuity, isolation, persistence across restarts."""

from __future__ import annotations

import uuid

from ..harness import Recorder, probe
from ._util import evidence, verdict


def _marker() -> str:
    return "ZEBRA-" + uuid.uuid4().hex[:6].upper()


def _remembers(ctx, result, marker: str) -> bool:
    """Mock: did the marker reach the model's prompt? Live: did the model recall it?"""
    if ctx.live:
        return marker in (result.text or "")
    return marker in ctx.mock.prompt_text()


QUESTION = "What code word did I give you earlier? Reply with just the code word."


@probe("SESS-01", "Same session + resume keeps conversation context", "sessions",
       "A second run(resume=True) with the same session_id sees the first turn's message.")
def sess_continuity(ctx):
    marker = _marker()
    ctx.script()
    with ctx.agent(instructions="You are a helpful assistant.", session_id="probe-sess-1") as agent:
        agent.run(f"Remember this code word: {marker}. Just say OK.", timeout_seconds=ctx.settings.timeout_s)
        ctx.script()
        result = agent.run(QUESTION, resume=True, timeout_seconds=ctx.settings.timeout_s)
    ok = _remembers(ctx, result, marker)
    ev = evidence(result, Recorder())
    ev["marker"] = marker
    return verdict(ok, f"code word visible on the follow-up turn: {ok}", ev)


@probe("SESS-02", "Different sessions are isolated", "sessions",
       "Context from session A never appears in a turn for session B.")
def sess_isolation(ctx):
    marker = _marker()
    ctx.script()
    with ctx.agent(instructions="You are a helpful assistant.", session_id="probe-sess-A") as a:
        a.run(f"Remember this code word: {marker}. Just say OK.", timeout_seconds=ctx.settings.timeout_s)
    ctx.script()
    with ctx.agent(instructions="You are a helpful assistant.", session_id="probe-sess-B") as b:
        result = b.run(QUESTION, resume=True, timeout_seconds=ctx.settings.timeout_s)
    leaked = _remembers(ctx, result, marker)
    ev = evidence(result, Recorder())
    ev["marker"] = marker
    return verdict(not leaked, f"session A's code word leaked into session B: {leaked}", ev)


@probe("SESS-03", "Session survives a runtime restart", "sessions",
       "After closing the agent (and its runtime), a new Agent with the same session_id + resume=True still has the context (durable local state).")
def sess_restart(ctx):
    marker = _marker()
    ctx.script()
    with ctx.agent(instructions="You are a helpful assistant.", session_id="probe-sess-durable") as a:
        a.run(f"Remember this code word: {marker}. Just say OK.", timeout_seconds=ctx.settings.timeout_s)
    ctx.script()
    with ctx.agent(instructions="You are a helpful assistant.", session_id="probe-sess-durable") as b:
        result = b.run(QUESTION, resume=True, timeout_seconds=ctx.settings.timeout_s)
    ok = _remembers(ctx, result, marker)
    ev = evidence(result, Recorder())
    ev["marker"] = marker
    return verdict(ok, f"code word available after restart: {ok}", ev)

from __future__ import annotations

from typing import Any

from ..harness import FAIL, INCONCLUSIVE, PASS, ProbeContext, Recorder


def run(ctx: ProbeContext, rec: Recorder, *, tools: list, prompt: str,
        session_id: str | None = None, use_callback: bool = True, **agent_kw: Any):
    """Run one turn and return (result, evidence)."""
    with ctx.agent(instructions=agent_kw.pop("instructions", "You are a test agent. Use the tools you are asked to use."),
                   tools=tools, session_id=session_id, **agent_kw) as agent:
        kwargs: dict[str, Any] = {"timeout_seconds": ctx.settings.timeout_s}
        if use_callback:
            kwargs["approval_callback"] = rec.callback
        result = agent.run(prompt, **kwargs)
    return result, evidence(result, rec)


def evidence(result: Any, rec: Recorder) -> dict[str, Any]:
    ev = rec.summary()
    if result is not None:
        ev.update(
            run_state=result.run_state,
            reply_excerpt=(result.text or "")[:240],
            tool_calls_stat=result.stats.get("tool_calls"),
            tool_errors_stat=result.stats.get("tool_errors"),
        )
    return ev


def no_attempt(ctx: ProbeContext, rec: Recorder, name: str) -> bool:
    """Live models may simply not call the tool; that is not a runtime bug."""
    return ctx.live and rec.ran(name) == 0 and rec.asked(name) == 0


def verdict(ok: bool, actual: str, ev: dict[str, Any], inconclusive: bool = False):
    if inconclusive:
        return INCONCLUSIVE, "model did not attempt the tool call; " + actual, ev
    return (PASS if ok else FAIL), actual, ev

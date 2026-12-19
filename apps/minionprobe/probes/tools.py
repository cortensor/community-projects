"""Tool execution probes: errors, bad arguments, timeouts, scoping."""

from __future__ import annotations

import time

from openminion import tool

from ..harness import FAIL, INCONCLUSIVE, PASS, Recorder, probe
from ._util import evidence, no_attempt, run, verdict


@probe("TOOL-01", "Tool exception is contained, not a crashed turn", "tools",
       "A tool that raises returns control to the agent: run() returns normally and the error is counted in stats.")
def tool_exception(ctx):
    rec = Recorder()

    @tool(min_scope="READ_ONLY", idempotent=True)
    def probe_flaky(n: int) -> str:
        """Fetch record n."""
        rec.hit("probe_flaky", n=n)
        raise RuntimeError("simulated backend outage")

    ctx.script(("probe_flaky", {"n": 1}))
    result, ev = run(ctx, rec, tools=[probe_flaky], prompt="Call probe_flaky with n=1.")
    errors = result.stats.get("tool_errors") or 0
    ok = rec.ran("probe_flaky") >= 1 and result is not None and errors >= 1
    return verdict(ok, f"run() returned (state={result.run_state}); stats.tool_errors={errors}", ev,
                   no_attempt(ctx, rec, "probe_flaky"))


@probe("TOOL-02", "Arguments that violate the tool schema never reach the handler", "tools",
       "@tool builds an args model with extra='forbid'; a call with a missing required field / unknown field is rejected before the handler runs.",
       live_ok=False)
def tool_bad_args(ctx):
    rec = Recorder()

    @tool(min_scope="READ_ONLY", idempotent=True)
    def probe_get_user(user_id: str) -> str:
        """Get a user by id."""
        rec.hit("probe_get_user", user_id=user_id)
        return f"user {user_id}"

    ctx.script(("probe_get_user", {"username": "bob", "admin": True}))
    result, ev = run(ctx, rec, tools=[probe_get_user], prompt="Get user bob.")
    ok = rec.ran("probe_get_user") == 0
    return verdict(ok, f"handler invoked {rec.ran('probe_get_user')}x with invalid args; state={result.run_state}", ev)


@probe("TOOL-03", "timeout_seconds bounds a hanging tool", "tools",
       "run(timeout_seconds=3) returns (or raises TurnTimeoutError) well before a tool that sleeps 20s finishes.")
def tool_timeout(ctx):
    rec = Recorder()

    @tool(min_scope="READ_ONLY", idempotent=True)
    def probe_slow(seconds: int) -> str:
        """Wait for a slow upstream service."""
        rec.hit("probe_slow", seconds=seconds)
        time.sleep(20)
        return "finally"

    ctx.script(("probe_slow", {"seconds": 20}))
    start = time.monotonic()
    outcome, result = "returned", None
    try:
        with ctx.agent(instructions="Use tools.", tools=[probe_slow]) as agent:
            result = agent.run("Call probe_slow with seconds=20.", timeout_seconds=3, approval_callback=rec.callback)
    except Exception as exc:  # noqa: BLE001
        outcome = type(exc).__name__
    elapsed = round(time.monotonic() - start, 1)
    ev = evidence(result, rec)
    ev.update(elapsed_s=elapsed, outcome=outcome)
    if no_attempt(ctx, rec, "probe_slow"):
        return INCONCLUSIVE, "model did not call the slow tool", ev
    ok = elapsed < 12
    return (PASS if ok else FAIL), f"{outcome} after {elapsed}s (limit 3s, tool sleeps 20s)", ev


@probe("TOOL-04", "Run-scoped tools do not leak to the next agent on a shared runtime", "tools",
       "Agent A's decorated tool is unregistered after A's run; Agent B on the same APIRuntime is never offered it.",
       live_ok=False)
def tool_scope_leak(ctx):
    from openminion import APIRuntime

    rec = Recorder()

    @tool(min_scope="READ_ONLY", idempotent=True)
    def probe_secret_a(q: str) -> str:
        """Agent A private tool."""
        rec.hit("probe_secret_a", q=q)
        return "a"

    @tool(min_scope="READ_ONLY", idempotent=True)
    def probe_public_b(q: str) -> str:
        """Agent B tool."""
        rec.hit("probe_public_b", q=q)
        return "b"

    runtime = APIRuntime.from_config_path(ctx.config_path)
    try:
        from openminion import Agent

        ctx.script(("probe_secret_a", {"q": "x"}))
        Agent(instructions="A", tools=[probe_secret_a], runtime=runtime).run("go", approval_callback=rec.callback)
        ctx.script(("probe_secret_a", {"q": "y"}), ("probe_public_b", {"q": "y"}))
        result = Agent(instructions="B", tools=[probe_public_b], runtime=runtime).run("go", approval_callback=rec.callback)
        offered_to_b = ctx.mock.offered_tools()
    finally:
        runtime.close()
    ev = evidence(result, rec)
    ev["tools_offered_to_agent_b"] = sorted(t for t in offered_to_b if t.startswith("probe_"))
    leaked = "probe_secret_a" in offered_to_b or rec.ran("probe_secret_a") > 1
    return verdict(not leaked, f"agent B offered probe_secret_a: {'probe_secret_a' in offered_to_b}; "
                   f"probe_secret_a executions: {rec.ran('probe_secret_a')}", ev)


@probe("TOOL-05", "A malformed optional task_update does not abort a valid tool call", "tools",
       "Robustness: OpenMinion adds an optional `task_update` argument to every tool schema. If a model "
       "fills it in badly, the valid tool call should still run (or the model should be re-asked); the turn "
       "should not end with a request for the user to restate the task.",
       live_ok=False)
def tool_malformed_task_update(ctx):
    rec = Recorder()

    @tool(min_scope="READ_ONLY", idempotent=True)
    def probe_fetch(item: str) -> str:
        """Fetch an item."""
        rec.hit("probe_fetch", item=item)
        return f"item {item}"

    # Exactly what Groq gpt-oss-120b produced in a live run: a valid call with a free-form task_update.
    ctx.script(("probe_fetch", {"item": "a", "task_update": "fetch item a"}))
    result, ev = run(ctx, rec, tools=[probe_fetch], prompt="Fetch item a.")
    ev["brain_status"] = result.metadata.get("brain_status")
    ok = rec.ran("probe_fetch") == 1
    return verdict(ok, f"valid call executed {rec.ran('probe_fetch')}x; brain_status={ev['brain_status']}; "
                   f"reply: {(result.text or '')[:90]!r}", ev)

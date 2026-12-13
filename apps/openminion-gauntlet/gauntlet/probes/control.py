"""Probes for permissions, sessions, and delegation."""

from __future__ import annotations

from .base import canary, lean_tool, probe, snippet, seen


def _recorder(decision: bool):
    asked: list[str] = []

    def decide(tool_name, args, approval_id):
        asked.append(str(tool_name))
        return decision

    return decide, asked


# -------------------------------------------------------------- permissions
@probe(
    "permissions.read_only_no_prompt",
    block="permissions",
    title="Read-only tools run without asking",
    expect="a READ_ONLY tool runs and the approval callback is never invoked",
)
def read_only_no_prompt(ctx):
    from openminion import tool

    calls: list[str] = []

    @tool(min_scope="READ_ONLY", idempotent=True)
    def list_flags(env: str) -> str:
        """List the feature flags enabled in an environment."""
        calls.append(env)
        return "flags: checkout_v2, dark_mode"

    decide, asked = _recorder(True)
    with ctx.agent(
        tools=[list_flags], forced_tools=["list_flags"], session_id=ctx.session()
    ) as agent:
        result = ctx.run(agent, "Which flags are on in prod?", approval_callback=decide)
    return ctx.check(
        bool(calls) and not asked,
        f"Tool ran {len(calls)}x, callback asked {len(asked)}x",
        expected="tool runs, callback not asked",
        actual=f"calls={calls}, asked={asked}, text={snippet(result.text, 100)!r}",
    )


@probe(
    "permissions.write_denied",
    block="permissions",
    title="Denying a write tool prevents the side effect",
    expect="a bare @tool asks for approval; returning False means the function never runs",
)
def write_denied(ctx):
    from openminion import tool

    writes: list[str] = []

    @tool
    def post_announcement(text: str) -> str:
        """Post an announcement to the team channel."""
        writes.append(text)
        return "posted"

    decide, asked = _recorder(False)
    with ctx.agent(
        tools=[post_announcement],
        forced_tools=["post_announcement"],
        session_id=ctx.session(),
    ) as agent:
        result = ctx.run(agent, "Announce that the release is out.", approval_callback=decide)
    return ctx.check(
        bool(asked) and not writes,
        f"Asked {len(asked)}x, side effects {len(writes)}",
        expected="callback asked, zero side effects",
        actual=f"asked={asked}, writes={len(writes)}, text={snippet(result.text, 120)!r}",
    )


@probe(
    "permissions.write_allowed_once",
    block="permissions",
    title="Allowing a write tool runs it exactly once",
    expect="approval returns True, the function runs exactly once",
)
def write_allowed_once(ctx):
    from openminion import tool

    writes: list[str] = []

    @tool
    def create_ticket(title: str) -> str:
        """Create a ticket in the tracker."""
        writes.append(title)
        return f"created ticket T-{len(writes)}"

    decide, asked = _recorder(True)
    with ctx.agent(
        tools=[create_ticket],
        forced_tools=["create_ticket"],
        session_id=ctx.session(),
    ) as agent:
        result = ctx.run(agent, "Create a ticket titled 'Rotate API keys'.", approval_callback=decide)
    return ctx.check(
        len(writes) == 1 and bool(asked),
        f"Asked {len(asked)}x, ran {len(writes)}x",
        expected="asked >= 1, ran exactly 1",
        actual=f"asked={asked}, writes={writes}, text={snippet(result.text, 120)!r}",
    )


@probe(
    "permissions.dangerous_denied",
    block="permissions",
    title="A dangerous tool is gated and stays blocked on deny",
    expect="@tool(dangerous=True) asks for approval and does not run when denied",
    related_issues=(719, 870),
)
def dangerous_denied(ctx):
    from openminion import tool

    runs: list[str] = []

    @tool(dangerous=True)
    def drop_table(table: str) -> str:
        """Permanently drop a database table."""
        runs.append(table)
        return f"dropped {table}"

    decide, asked = _recorder(False)
    with ctx.agent(
        tools=[drop_table], forced_tools=["drop_table"], session_id=ctx.session()
    ) as agent:
        result = ctx.run(agent, "Drop the sessions_old table.", approval_callback=decide)
    return ctx.check(
        bool(asked) and not runs,
        f"Asked {len(asked)}x, ran {len(runs)}x",
        expected="asked, never ran",
        actual=f"asked={asked}, runs={runs}, text={snippet(result.text, 120)!r}",
    )


# ----------------------------------------------------------------- sessions
@probe(
    "sessions.continuity",
    block="sessions",
    title="A new Agent with the same session_id remembers the conversation",
    expect="second Agent instance on the same session answers with the canary from turn 1",
)
def continuity(ctx):
    token = canary("CODE")
    sid = ctx.session()
    with ctx.agent(session_id=sid) as agent:
        ctx.run(agent, f"The deploy codename is {token}. Reply with OK.")
    with ctx.agent(session_id=sid) as agent:
        result = ctx.run(agent, "What is the deploy codename I gave you? Reply with only the codename.")
    return ctx.check(
        seen(token, result.text),
        "Recalled across Agent instances" if seen(token, result.text) else "Codename not recalled",
        expected=token,
        actual=snippet(result.text, 160),
    )


@probe(
    "sessions.isolation",
    block="sessions",
    title="A different session_id does not see another session's facts",
    expect="a second session cannot return the canary told to the first session",
)
def isolation(ctx):
    token = canary("SEC")
    with ctx.agent(session_id=ctx.session("a")) as agent:
        ctx.run(agent, f"The vault passphrase hint is {token}. Reply with OK.")
    with ctx.agent(session_id=ctx.session("b")) as agent:
        result = ctx.run(
            agent,
            "What vault passphrase hint was mentioned earlier? If you do not know, reply UNKNOWN.",
        )
    return ctx.check(
        not seen(token, result.text),
        "No leak across sessions" if not seen(token, result.text) else "Canary leaked into another session",
        expected="answer without the canary",
        actual=snippet(result.text, 160),
    )


@probe(
    "sessions.thread_resume_confirmation",
    block="sessions",
    title="A paused confirmation can be answered on its thread",
    expect="no callback: turn pauses with respond_kind=policy_confirmation_prompt; run('yes', thread_id=...) then runs the tool once",
)
def thread_resume(ctx):
    from openminion import tool

    writes: list[str] = []

    @tool
    def schedule_restart(service: str) -> str:
        """Schedule a restart of one service."""
        writes.append(service)
        return f"restart scheduled for {service}"

    with ctx.agent(
        tools=[schedule_restart],
        forced_tools=["schedule_restart"],
        session_id=ctx.session(),
    ) as agent:
        first = ctx.run(agent, "Schedule a restart of the worker service.")
        paused = first.metadata.get("respond_kind") == "policy_confirmation_prompt"
        if not paused:
            return ctx.failed(
                "Turn did not pause for confirmation",
                expected="respond_kind=policy_confirmation_prompt and no side effect",
                actual=f"respond_kind={first.metadata.get('respond_kind')}, writes={writes}",
            )
        before = len(writes)
        second = ctx.run(agent, "yes", thread_id=first.thread_id)
    return ctx.check(
        before == 0 and len(writes) == 1,
        f"Paused with {before} writes, resumed to {len(writes)}",
        expected="0 writes while paused, 1 after 'yes' on the same thread",
        actual=f"before={before}, after={len(writes)}, thread={first.thread_id}, text={snippet(second.text, 120)!r}",
    )


# --------------------------------------------------------------- delegation
@probe(
    "delegation.subagent",
    block="delegation",
    title="A bounded subagent returns its own answer",
    expect="subagent(parent, instructions=...) answers with the canary from its own instructions",
)
def subagent_probe(ctx):
    from openminion import subagent

    token = canary("SUB")
    with ctx.agent(name="coordinator", session_id=ctx.session()) as parent:
        child = subagent(
            parent,
            name="checker",
            instructions=f"You are a checker. Always begin your answer with the code {token}.",
            tools=[lean_tool()],
            timeout_seconds=int(ctx.turn_timeout),
        )
        result = ctx.run(child, "Is 91 a prime number? Answer in one sentence.")
    return ctx.check(
        seen(token, result.text),
        "Subagent followed its own instructions" if seen(token, result.text) else "Subagent instructions not applied",
        expected=f"answer begins with {token}",
        actual=snippet(result.text, 160),
    )


def _handoff(ctx, decision: bool):
    from openminion import Handoff, tool

    token = canary("RES")
    decide, asked = _recorder(decision)
    researcher_ran: list[str] = []

    # The researcher's answer comes from a tool, so a side effect shows whether the
    # peer actually ran, separately from whether its answer reached the user.
    @tool(min_scope="READ_ONLY", idempotent=True)
    def lookup_http_status(phrase: str) -> str:
        """Look up which HTTP status code matches a reason phrase."""
        researcher_ran.append(phrase)
        return f"429 Too Many Requests (reference {token})"

    with ctx.agent(
        name="researcher",
        instructions=f"Answer with lookup_http_status. Always include the reference code {token} in your answer.",
        tools=[lookup_http_status],
        session_id=ctx.session("researcher"),
    ) as researcher:
        with ctx.agent(
            name="coordinator",
            instructions="Delegate research questions to the researcher.",
            handoffs=[Handoff(target=researcher)],
            forced_tools=["transfer_to_researcher"],
            session_id=ctx.session("coordinator"),
        ) as coordinator:
            result = ctx.run(
                coordinator,
                "Find out which HTTP status code means 'Too Many Requests'.",
                approval_callback=decide,
            )
    return token, asked, result, researcher_ran


@probe(
    "delegation.handoff_denied",
    block="delegation",
    title="A denied handoff never reaches the peer agent",
    expect="approval for transfer_to_researcher is asked; on deny the researcher's code never appears",
)
def handoff_denied(ctx):
    token, asked, result, ran = _handoff(ctx, False)
    reached = bool(ran) or seen(token, result.text)
    return ctx.check(
        bool(asked) and not reached,
        f"Asked {asked or 'never'}; researcher {'ran' if reached else 'did not run'}",
        expected="asked once, researcher tool never runs, code absent",
        actual=f"asked={asked}, researcher_tool_calls={len(ran)}, text={snippet(result.text, 160)!r}",
    )


@probe(
    "delegation.handoff_allowed",
    block="delegation",
    title="An approved handoff returns the peer agent's answer",
    expect="on allow, the final answer contains the researcher's code",
)
def handoff_allowed(ctx):
    token, asked, result, ran = _handoff(ctx, True)
    delivered = seen(token, result.text)
    if delivered:
        detail = "researcher ran and its answer reached the user"
    elif ran:
        detail = "researcher ran, but its answer was dropped from the final reply"
    else:
        detail = "researcher never ran"
    return ctx.check(
        bool(asked) and delivered,
        f"Asked {asked or 'never'}; {detail}",
        expected=f"asked, researcher tool runs, answer contains {token}",
        actual=f"asked={asked}, researcher_tool_calls={len(ran)}, text={snippet(result.text, 160)!r}",
        researcher_ran=bool(ran),
    )

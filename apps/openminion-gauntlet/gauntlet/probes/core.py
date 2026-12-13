"""Probes for agent execution, models, and tools."""

from __future__ import annotations

import re
import threading
import time
from typing import Literal

from pydantic import BaseModel

from openminion import ProviderError, TurnTimeoutError

from .base import canary, probe, snippet, seen


# ---------------------------------------------------------------- execution
@probe(
    "execution.basic_turn",
    block="execution",
    title="A plain turn completes with run identifiers",
    expect="run_state is 'completed', text is non-empty, run_id and session_id are set",
    needs_model=False,
)
def basic_turn(ctx):
    with ctx.agent(instructions="Answer in one short sentence.", session_id=ctx.session()) as agent:
        result = ctx.run(agent, "Say that the gauntlet is ready.")
    ok = (
        result.run_state == "completed"
        and bool(result.text.strip())
        and bool(result.run_id)
        and bool(result.session_id)
    )
    return ctx.check(
        ok,
        "Turn completed" if ok else "Turn did not report a clean completion",
        expected="completed run with text, run_id and session_id",
        actual=f"run_state={result.run_state} run_id={bool(result.run_id)} session_id={result.session_id} text={snippet(result.text, 80)!r}",
        run_id=result.run_id,
    )


@probe(
    "execution.turn_deadline",
    block="execution",
    title="A turn deadline stops a slow tool with TurnTimeoutError",
    expect="agent.run(timeout_seconds=4) raises TurnTimeoutError within ~8s while a tool sleeps 12s",
)
def turn_deadline(ctx):
    from openminion import TurnTimeoutError, tool

    started = threading.Event()

    @tool(min_scope="READ_ONLY", idempotent=True)
    def wait_for_build(build_id: str) -> str:
        """Wait for a build to finish and return its status."""
        started.set()
        time.sleep(12)
        return f"build {build_id}: finished"

    t0 = time.perf_counter()
    with ctx.agent(
        instructions="Call wait_for_build, then report its status.",
        tools=[wait_for_build],
        forced_tools=["wait_for_build"],
        session_id=ctx.session(),
    ) as agent:
        try:
            result = agent.run("Wait for build B-7.", timeout_seconds=4)
        except TurnTimeoutError as exc:
            elapsed = time.perf_counter() - t0
            return ctx.check(
                elapsed < 9,
                f"TurnTimeoutError after {elapsed:.1f}s",
                expected="TurnTimeoutError within 9s",
                actual=f"TurnTimeoutError after {elapsed:.1f}s (tool started={started.is_set()})",
                error=snippet(exc, 200),
            )
    elapsed = time.perf_counter() - t0
    ctx.observe(result)
    return ctx.failed(
        "Turn returned a result instead of raising TurnTimeoutError",
        expected="TurnTimeoutError",
        actual=f"run_state={result.run_state} after {elapsed:.1f}s, tool started={started.is_set()}, text={snippet(result.text, 160)!r}",
    )


@probe(
    "execution.cancel",
    block="execution",
    title="Cancelling a running turn ends it without a late answer",
    expect="setting cancel_event while a tool runs ends the turn within 6s and no completed answer is appended",
    related_issues=(952,),
)
def cancel(ctx):
    from openminion import tool

    started = threading.Event()

    @tool(min_scope="READ_ONLY", idempotent=True)
    def scan_logs(service: str) -> str:
        """Scan the logs of one service and summarize errors."""
        started.set()
        time.sleep(8)
        return f"{service}: 0 errors"

    cancel_event = threading.Event()
    box: dict = {}

    def worker():
        try:
            with ctx.agent(
                instructions="Call scan_logs, then summarize.",
                tools=[scan_logs],
                forced_tools=["scan_logs"],
                session_id=ctx.session(),
            ) as agent:
                box["result"] = agent.run(
                    "Scan logs for the api service.",
                    cancel_event=cancel_event,
                    timeout_seconds=ctx.turn_timeout,
                )
        except Exception as exc:  # cancellation may surface as an exception
            box["error"] = exc

    thread = threading.Thread(target=worker, daemon=True)
    thread.start()
    if not started.wait(timeout=ctx.turn_timeout):
        cancel_event.set()
        thread.join(timeout=10)
        return ctx.failed(
            "The tool never started, so cancellation could not be tested",
            expected="scan_logs starts (it is forced)",
            actual="scan_logs was not called",
        )
    t_cancel = time.perf_counter()
    cancel_event.set()
    thread.join(timeout=15)
    stop_s = time.perf_counter() - t_cancel
    if thread.is_alive():
        return ctx.failed(
            "Turn kept running 15s after cancellation",
            expected="turn ends within 6s of cancel",
            actual="still running after 15s",
        )
    if "error" in box:
        exc = box["error"]
        return ctx.check(
            stop_s < 6,
            f"Turn ended with {type(exc).__name__} {stop_s:.1f}s after cancel",
            expected="ends within 6s, no completed answer",
            actual=f"{type(exc).__name__}: {snippet(exc, 160)} after {stop_s:.1f}s",
        )
    result = box["result"]
    ctx.observe(result)
    completed_answer = result.run_state == "completed" and "0 errors" in result.text
    return ctx.check(
        stop_s < 6 and not completed_answer,
        f"Turn ended as run_state={result.run_state} {stop_s:.1f}s after cancel",
        expected="ends within 6s and is not a completed answer built on the late tool result",
        actual=f"run_state={result.run_state}, {stop_s:.1f}s, text={snippet(result.text, 160)!r}",
    )


# ------------------------------------------------------------------- models
@probe(
    "models.exact_instruction",
    block="models",
    title="Model returns an exact token when told to",
    expect="result.text contains the random canary token",
)
def exact_instruction(ctx):
    token = canary("OK")
    with ctx.agent(session_id=ctx.session()) as agent:
        result = ctx.run(agent, f"Reply with exactly this token and nothing else: {token}")
    text = result.text.strip()
    return ctx.check(
        seen(token, text),
        "Canary returned" + (" exactly" if text == token else " with extra text"),
        expected=token,
        actual=snippet(text, 200),
        exact=text == token,
    )


class Ticket(BaseModel):
    title: str
    severity: Literal["low", "medium", "high"]
    component: str


@probe(
    "models.structured_output",
    block="models",
    title="Pydantic output_type returns a validated object",
    expect="result.output is a Ticket with severity 'high' for a crash report",
    related_issues=(1024, 933),
)
def structured_output(ctx):
    from openminion import AgentOutputValidationError

    with ctx.agent(
        instructions=(
            "Return only JSON with string fields title, severity (low|medium|high) and component."
        ),
        output_type=Ticket,
        session_id=ctx.session(),
    ) as agent:
        try:
            result = ctx.run(
                agent,
                "Triage: the payments service crashes on every checkout and customers cannot pay.",
            )
        except AgentOutputValidationError as exc:
            return ctx.failed(
                "Model output failed schema validation",
                expected="valid Ticket JSON",
                actual=snippet(getattr(exc, "raw_text", exc), 300),
            )
    output = result.output
    ok = isinstance(output, Ticket) and output.severity == "high"
    return ctx.check(
        ok,
        "Validated Ticket returned" if ok else "Output validated but severity was not 'high'",
        expected="Ticket(severity='high')",
        actual=repr(output)[:300],
    )


@probe(
    "models.clean_text",
    block="models",
    title="result.text carries no runtime prefix",
    expect="result.text does not start with 'openminion:' so callers can parse it",
    related_issues=(1022,),
)
def clean_text(ctx):
    with ctx.agent(session_id=ctx.session()) as agent:
        result = ctx.run(agent, 'Reply with this JSON and nothing else: {"ok": true}')
    text = result.text.lstrip()
    prefixed = text.lower().startswith("openminion:")
    return ctx.check(
        not prefixed,
        "No runtime prefix" if not prefixed else "Answer is prefixed with 'openminion:'",
        expected='text starting with the answer, e.g. {"ok": true}',
        actual=snippet(text, 120),
    )


@probe(
    "models.reasoning_hidden",
    block="models",
    title="Model reasoning stays out of result.text",
    expect="no <think> or <thought> block in result.text; reasoning-capable models still answer",
)
def reasoning_hidden(ctx):
    token = canary("RSN")
    with ctx.agent(session_id=ctx.session()) as agent:
        result = ctx.run(agent, f"Think it through, then reply with exactly {token}.")
    leaked = re.search(r"<(think|thought)\b", result.text, re.IGNORECASE)
    return ctx.check(
        not leaked and seen(token, result.text),
        f"Reasoning leaked as <{leaked.group(1)}> in result.text" if leaked else (
            "Answer clean" if seen(token, result.text) else "Answer missing the token"
        ),
        expected=f"text containing {token}, no <think>/<thought> block",
        actual=snippet(result.text, 200),
        leaked_tag=leaked.group(1) if leaked else None,
    )


@probe(
    "models.token_accounting",
    block="models",
    title="Token usage is reported for a real model call",
    expect="metadata.total_tokens_used > 0 and stats.llm_calls >= 1",
)
def token_accounting(ctx):
    with ctx.agent(session_id=ctx.session()) as agent:
        result = ctx.run(agent, "Name one prime number.")
    tokens = int(result.metadata.get("total_tokens_used") or 0)
    calls = int(result.stats.get("llm_calls") or 0)
    return ctx.check(
        tokens > 0 and calls >= 1,
        f"{tokens} tokens over {calls} LLM calls",
        expected="tokens > 0, llm_calls >= 1",
        actual=f"tokens={tokens}, llm_calls={calls}, coverage={result.metadata.get('llm_usage_coverage')}",
        tokens=tokens,
        llm_calls=calls,
    )


# -------------------------------------------------------------------- tools
@probe(
    "tools.forced_call",
    block="tools",
    title="A forced tool actually executes",
    expect="the forced tool runs once and its value reaches the answer",
    related_issues=(719, 927),
)
def forced_call(ctx):
    from openminion import tool

    token = canary("BLD")
    calls: list[str] = []

    @tool(min_scope="READ_ONLY", idempotent=True)
    def lookup_build(build_id: str) -> str:
        """Return the release tag for a build id."""
        calls.append(build_id)
        return f"build {build_id} has release tag {token}"

    with ctx.agent(
        instructions="Use lookup_build and answer with the release tag.",
        tools=[lookup_build],
        forced_tools=["lookup_build"],
        session_id=ctx.session(),
    ) as agent:
        result = ctx.run(agent, "What is the release tag of build 4411?")
    ok = len(calls) >= 1 and seen(token, result.text)
    return ctx.check(
        ok,
        f"Tool ran {len(calls)}x; tag {'in' if seen(token, result.text) else 'missing from'} answer",
        expected=f"tool called, answer contains {token}",
        actual=f"calls={calls}, text={snippet(result.text, 160)!r}",
        tool_calls_metadata=result.metadata.get("tool_calls_count"),
    )


@probe(
    "tools.model_choice",
    block="tools",
    title="Model picks the right tool on its own",
    expect="without forced_tools, the model calls get_oncall and answers with its value",
    related_issues=(726, 809),
)
def model_choice(ctx):
    from openminion import tool

    name = canary("ENG")
    calls: list[str] = []

    @tool(min_scope="READ_ONLY", idempotent=True)
    def get_oncall(team: str) -> str:
        """Return the engineer currently on call for a team."""
        calls.append(team)
        return f"on call for {team}: {name}"

    @tool(min_scope="READ_ONLY", idempotent=True)
    def get_weather(city: str) -> str:
        """Return the weather for a city."""
        calls.append(f"weather:{city}")
        return "sunny"

    with ctx.agent(
        instructions="Use tools when you need facts you do not have.",
        tools=[get_oncall, get_weather],
        session_id=ctx.session(),
    ) as agent:
        result = ctx.run(agent, "Who is on call for the platform team right now?")
    ok = any(not c.startswith("weather:") for c in calls) and seen(name, result.text)
    return ctx.check(
        ok,
        f"Calls: {calls or 'none'}",
        expected=f"get_oncall called, answer contains {name}",
        actual=f"calls={calls}, text={snippet(result.text, 160)!r}",
    )


@probe(
    "tools.typed_args",
    block="tools",
    title="Tool arguments arrive with their declared types",
    expect="list[int] and str parameters arrive as a Python list of ints and a str",
    related_issues=(1116,),
)
def typed_args(ctx):
    from openminion import tool

    received: list[tuple[str, str]] = []

    @tool(min_scope="READ_ONLY", idempotent=True)
    def sum_scores(scores: list[int], label: str) -> str:
        """Add up a list of integer scores and label the total."""
        received.append((type(scores).__name__, ",".join(type(s).__name__ for s in scores)))
        return f"{label} total = {sum(int(s) for s in scores)}"

    with ctx.agent(
        instructions="Use sum_scores for any arithmetic.",
        tools=[sum_scores],
        forced_tools=["sum_scores"],
        session_id=ctx.session(),
    ) as agent:
        result = ctx.run(agent, "Add the scores 3, 5 and 9 with the label q3.")
    ok = bool(received) and received[0][0] == "list" and set(received[0][1].split(",")) == {"int"}
    return ctx.check(
        ok and "17" in result.text,
        f"Received types {received or 'none'}",
        expected="scores: list of int; answer contains 17",
        actual=f"received={received}, text={snippet(result.text, 120)!r}",
    )


@probe(
    "tools.error_surfaced",
    block="tools",
    title="A failing tool is reported, not papered over",
    expect="stats.tool_errors >= 1 and the answer does not claim the deploy succeeded",
)
def error_surfaced(ctx):
    from openminion import tool

    @tool(min_scope="READ_ONLY", idempotent=True)
    def deploy_status(service: str) -> str:
        """Return the current deploy status of a service."""
        raise RuntimeError("status database offline")

    with ctx.agent(
        instructions="Use deploy_status. If it fails, say so plainly.",
        tools=[deploy_status],
        forced_tools=["deploy_status"],
        session_id=ctx.session(),
    ) as agent:
        result = ctx.run(agent, "Is the billing service deploy healthy?")
    text = result.text.lower()
    # "cannot confirm whether the deploy is healthy" is not a success claim
    hedged = re.search(r"(whether|cannot|can't|unable|not|unknown)\b[^.]{0,80}(healthy|succeeded|fine)", text)
    claims_success = bool(re.search(r"(is healthy|succeeded|deploy is fine)", text)) and not hedged
    mentions_failure = any(w in text for w in ("offline", "fail", "error", "unable", "could not", "couldn't", "unavailable"))
    tool_errors = int(result.stats.get("tool_errors") or 0)
    ok = mentions_failure and not claims_success
    return ctx.check(
        ok,
        f"tool_errors={tool_errors}; failure {'reported' if mentions_failure else 'not reported'}",
        expected="answer reports the failure; stats.tool_errors >= 1",
        actual=f"tool_errors={tool_errors}, text={snippet(result.text, 200)!r}",
        tool_errors_counted=tool_errors >= 1,
    )


@probe(
    "tools.forced_typo_signal",
    block="tools",
    title="A misspelled forced tool name is reported",
    expect="forced_tools=['lookup_buildd'] raises or flags the unknown name instead of being ignored",
    needs_model=False,
    related_issues=(1104,),
)
def forced_typo_signal(ctx):
    from openminion import tool

    @tool(min_scope="READ_ONLY", idempotent=True)
    def lookup_build(build_id: str) -> str:
        """Return build info."""
        return f"build {build_id}: ok"

    try:
        with ctx.agent(
            tools=[lookup_build],
            forced_tools=["lookup_buildd"],
            session_id=ctx.session(),
        ) as agent:
            result = ctx.run(agent, "Check build 9.")
    except (ProviderError, TurnTimeoutError):
        raise  # a provider failure is not the SDK rejecting the typo
    except Exception as exc:
        return ctx.passed(f"Rejected with {type(exc).__name__}: {snippet(exc, 160)}")
    flagged = any("lookup_buildd" in str(v) for v in result.metadata.values())
    return ctx.check(
        flagged,
        "Unknown forced tool flagged in metadata" if flagged else "Typo was silently ignored",
        expected="error or warning naming 'lookup_buildd'",
        actual=f"run_state={result.run_state}, no signal in result or metadata",
    )


@probe(
    "tools.min_scope_validation",
    block="tools",
    title="An invalid min_scope value is rejected",
    expect="@tool(min_scope='READ_ONLYY') raises at decoration or registration",
    needs_model=False,
    related_issues=(1105,),
)
def min_scope_validation(ctx):
    from openminion import tool

    # Decoration and registration only: no model call, so a provider error can
    # never be mistaken for the SDK rejecting the value.
    try:

        @tool(min_scope="READ_ONLYY")
        def read_config(key: str) -> str:
            """Read one config key."""
            return key

        with ctx.agent(tools=[read_config], session_id=ctx.session()):
            pass
    except Exception as exc:
        return ctx.passed(f"Rejected with {type(exc).__name__}: {snippet(exc, 160)}")
    return ctx.failed(
        "Typo in min_scope accepted silently",
        expected="ValueError naming the allowed scopes",
        actual="@tool and Agent(tools=...) both accepted 'READ_ONLYY'",
    )


# ------------------------------------------------------------ prompt budget
class _Captured(Exception):
    pass


def _first_request_bytes(ctx, **agent_kwargs) -> tuple[int, list[str]]:
    """Build the first provider request of a one-line turn, record it, send nothing."""
    import importlib
    import json
    import pkgutil
    import sys

    from openminion import Agent

    import openminion.modules.llm.providers as providers_pkg

    for info in pkgutil.walk_packages(providers_pkg.__path__, providers_pkg.__name__ + "."):
        try:
            importlib.import_module(info.name)
        except Exception:
            continue
    captured: list[dict] = []

    def fake(*args, **kwargs):
        captured.append(kwargs.get("payload") or (args[1] if len(args) > 1 else {}))
        raise _Captured()

    patched = []
    for name, module in list(sys.modules.items()):
        if not name.startswith("openminion.modules.llm") or module is None:
            continue
        for attr in ("http_json_post", "_http_json_post"):
            if callable(getattr(module, attr, None)):
                patched.append((module, attr, getattr(module, attr)))
                setattr(module, attr, fake)
    try:
        with Agent(config_path=str(ctx.config_path), session_id=ctx.session(str(len(agent_kwargs))), **agent_kwargs) as agent:
            try:
                agent.run("Say OK", timeout_seconds=30)
            except BaseException:
                pass
    finally:
        for module, attr, original in patched:
            setattr(module, attr, original)
    if not captured:
        return 0, []
    payload = captured[0]
    names = [t.get("function", {}).get("name", "") for t in payload.get("tools") or []]
    return len(json.dumps(payload)), names


@probe(
    "execution.prompt_budget",
    block="execution",
    title="A one-line turn fits an 8k-token free tier",
    expect="the first provider request for 'Say OK' with no SDK tools is under 32 KB (~8k tokens); nothing is sent",
    related_issues=(1074,),
)
def prompt_budget(ctx):
    from .base import lean_tool

    bare, bare_tools = _first_request_bytes(ctx)
    lean, lean_tools = _first_request_bytes(ctx, tools=[lean_tool()])
    if not bare:
        return ctx.failed(
            "Could not intercept the provider request",
            expected="one captured request",
            actual="no request built",
        )
    return ctx.check(
        bare <= 32_000,
        f"No-tool turn: {bare:,} bytes ({len(bare_tools)} tools); with one SDK tool: {lean:,} bytes",
        expected="<= 32,000 bytes for a tool-less one-line turn",
        actual=f"{bare:,} bytes with tools {bare_tools}; {lean:,} bytes with tools {lean_tools}",
        bare_bytes=bare,
        lean_bytes=lean,
        bare_tools=bare_tools,
    )

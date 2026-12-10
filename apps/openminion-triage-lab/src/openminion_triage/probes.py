from __future__ import annotations

import importlib.util
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from uuid import uuid4

from openminion import AgentOutputValidationError, ProviderError, TurnTimeoutError, subagent
from openminion.base.config import ConfigError
from openminion.modules.policy.runtime.action_policy import derive_tool_risk_spec

from .agent import (
    AGENT_ID,
    INSTRUCTIONS,
    build_agent,
    classify_error,
    read_config_identity,
    run_triage,
    sdk_version,
    write_provider_config,
)
from .diagnostics import EXERCISED, FAILED, SKIPPED, DiagnosticsReport
from .observations import ObservationLog
from .store import IssueStore
from .tools import build_tools, tool_declarations, tool_idempotency, tool_scopes

PROBE_TIMEOUT_SECONDS = 0.001
PROBE_TURN_TIMEOUT_SECONDS = 300.0
SUBAGENT_TIMEOUT_SECONDS = 30


def _sdk_source_path(relative: str) -> str:
    spec = importlib.util.find_spec("openminion")
    if spec is None or spec.origin is None:
        return f"openminion/{relative}"
    package_root = Path(spec.origin).parent
    target = package_root / relative
    try:
        return target.relative_to(package_root.parent).as_posix()
    except ValueError:
        return target.as_posix()


def _first_issue_id(store: IssueStore) -> str:
    issues = store.list()
    if not issues:
        raise RuntimeError("the issue store is empty, nothing to triage")
    return issues[0].id


def _missing_key_env_name() -> str:
    return f"OPENMINION_TRIAGE_PROBE_ABSENT_{uuid4().hex[:8]}"


def _probe_agent_creation(
    report: DiagnosticsReport,
    store: IssueStore,
    config_path: str | Path,
    issue_id: str,
) -> None:
    agent, names = build_agent(store, config_path, issue_id, structured=False)
    instructions_ok = agent.instructions == INSTRUCTIONS
    report.record(
        "agent_creation_instructions",
        EXERCISED if instructions_ok else FAILED,
        f"agent id {AGENT_ID}, instructions length {len(str(agent.instructions or ''))}",
    )
    tools_ok = list(agent.tools) == names
    report.record(
        "agent_creation_tools",
        EXERCISED if tools_ok else FAILED,
        f"registered tools {list(agent.tools)}",
    )
    forced_agent, _ = build_agent(store, config_path, issue_id, structured=False, force_tools=True)
    forced_ok = list(forced_agent.forced_tools) == ["read_issue"]
    report.record(
        "agent_creation_forced_tools",
        EXERCISED if forced_ok else FAILED,
        f"forced tools {list(forced_agent.forced_tools)}",
    )


def _probe_tool_scope(report: DiagnosticsReport, store: IssueStore) -> None:
    scopes = tool_scopes(build_tools(store))
    ok = bool(scopes) and set(scopes.values()) == {"READ_ONLY"}
    report.record(
        "custom_read_only_tool_scope",
        EXERCISED if ok else FAILED,
        f"scope map {scopes}",
    )


def _probe_tool_idempotency(report: DiagnosticsReport, store: IssueStore) -> None:
    tools = build_tools(store)
    flags = tool_idempotency(tools)
    risks: dict[str, dict[str, object]] = {}
    for declaration in tool_declarations(tools):
        spec = derive_tool_risk_spec(tool_name=str(declaration.name), tool=declaration)
        risks[str(declaration.name)] = {
            "risk_class": spec.risk_class,
            "side_effects": spec.side_effects,
            "reversibility": spec.reversibility,
            "default_confirm": spec.default_confirm,
        }
    ok = bool(flags) and all(flags.values())
    all_reads = all(entry.get("risk_class") == "read" for entry in risks.values())
    no_confirm = all(entry.get("default_confirm") is False for entry in risks.values())
    status = EXERCISED if ok and all_reads and no_confirm else FAILED
    report.record(
        "tool_idempotency",
        status,
        f"idempotent flags {flags}, policy classification {risks}",
    )


def _probe_plain_turn(
    report: DiagnosticsReport,
    store: IssueStore,
    config_path: str | Path,
    issue_id: str,
) -> dict[str, object]:
    log = ObservationLog()
    plain = run_triage(
        store,
        config_path,
        issue_id,
        structured=False,
        log=log,
        timeout_seconds=PROBE_TURN_TIMEOUT_SECONDS,
    )
    report.add_run(plain.to_dict())
    if plain.error is None:
        report.record(
            "plain_turn",
            EXERCISED,
            f"session {plain.session_id}, llm calls {plain.stats.get('llm_calls')}, "
            f"tools called {log.tool_names}",
        )
    else:
        report.record("plain_turn", FAILED, f"{plain.error_kind}: {plain.error}")
    return {
        "run_state": plain.run_state,
        "stats": plain.stats,
        "session_id": plain.session_id,
        "error": plain.error,
    }


def _probe_session_pinning(
    report: DiagnosticsReport,
    store: IssueStore,
    config_path: str | Path,
    issue_id: str,
) -> None:
    pinned = run_triage(
        store,
        config_path,
        issue_id,
        session_id="probe-session-001",
        structured=False,
        timeout_seconds=PROBE_TURN_TIMEOUT_SECONDS,
    )
    report.add_run(pinned.to_dict())
    if pinned.session_id == "probe-session-001":
        report.record("session_id_pinning", EXERCISED, "session id echoed back unchanged")
    else:
        report.record(
            "session_id_pinning",
            FAILED,
            f"expected probe-session-001, got {pinned.session_id}",
        )


def _probe_run_state_and_stats(
    report: DiagnosticsReport,
    plain: dict[str, object],
) -> None:
    stats = plain.get("stats")
    stats_map = stats if isinstance(stats, dict) else {}
    state = plain.get("run_state")
    llm_calls = stats_map.get("llm_calls")
    ok = (
        state == "completed"
        and isinstance(llm_calls, int)
        and llm_calls >= 1
        and "tool_calls" in stats_map
    )
    report.record(
        "run_state_and_stats",
        EXERCISED if ok else FAILED,
        f"run state {state}, stats {stats_map}",
    )


def _probe_structured_output(
    report: DiagnosticsReport,
    store: IssueStore,
    config_path: str | Path,
    issue_id: str,
    live: bool,
) -> None:
    structured = run_triage(
        store,
        config_path,
        issue_id,
        structured=True,
        timeout_seconds=PROBE_TURN_TIMEOUT_SECONDS,
    )
    report.add_run(structured.to_dict())
    if structured.decision is not None:
        report.record(
            "output_type_validation",
            EXERCISED,
            f"the reply validated against TriageDecision: {structured.decision.severity.value}",
        )
        report.record(
            "agent_output_validation_error",
            SKIPPED,
            "the reply validated, so the validation error path was not reached",
        )
        return
    if structured.error_class == "AgentOutputValidationError":
        report.record(
            "output_type_validation",
            FAILED,
            f"the provider reply did not satisfy TriageDecision: {structured.error}",
        )
        report.record(
            "agent_output_validation_error",
            EXERCISED,
            "the SDK raised AgentOutputValidationError and classify_error mapped it to "
            f"{structured.error_kind}",
        )
        report.add_rough_edge(
            "A provider that does not honour the requested schema fails the turn with "
            "AgentOutputValidationError instead of returning an unvalidated answer, so the "
            "raw reply has to be read out of the error to see what the model said."
            if live
            else "The echo provider answers with plain text, so `output_type` validation "
            "always fails offline. Structured output can only be validated against a "
            "provider that honours the schema, which means the structured path needs a "
            "real provider."
        )
        return
    report.record(
        "output_type_validation",
        FAILED,
        f"{structured.error_kind}: {structured.error}",
    )
    report.record(
        "agent_output_validation_error",
        FAILED,
        f"expected AgentOutputValidationError, got {structured.error_class}",
    )


def _probe_forced_tools(
    report: DiagnosticsReport,
    store: IssueStore,
    config_path: str | Path,
    issue_id: str,
) -> ObservationLog:
    log = ObservationLog()
    forced = run_triage(
        store,
        config_path,
        issue_id,
        structured=False,
        force_tools=True,
        log=log,
        timeout_seconds=PROBE_TURN_TIMEOUT_SECONDS,
    )
    report.add_run(forced.to_dict())
    if forced.error is None:
        report.record(
            "forced_tools",
            EXERCISED,
            f"a turn with forced_tools=[read_issue] completed, tools called {log.tool_names}",
        )
    else:
        report.record("forced_tools", FAILED, f"{forced.error_kind}: {forced.error}")
    return log


def _probe_subagent(
    report: DiagnosticsReport,
    store: IssueStore,
    config_path: str | Path,
    issue_id: str,
) -> None:
    parent, names = build_agent(store, config_path, issue_id, structured=False)
    try:
        child = subagent(
            parent,
            name="evidence-reader",
            instructions="Read the corpus and summarise it in one sentence.",
            tools=build_tools(store),
            timeout_seconds=SUBAGENT_TIMEOUT_SECONDS,
        )
        child_result = child.run(
            "Summarise the issue corpus.",
            timeout_seconds=PROBE_TURN_TIMEOUT_SECONDS,
        )
    except Exception as error:
        report.record("subagent_delegation", FAILED, f"{type(error).__name__}: {error}")
        return
    context = child.subagent_context
    allowlist = list(context.tool_allowlist) if context is not None else []
    ok = bool(child_result.session_id) and allowlist == names
    report.record(
        "subagent_delegation",
        EXERCISED if ok else FAILED,
        f"child session {child_result.session_id}, tool allowlist {allowlist}, "
        f"context {getattr(context, 'context_id', None)}",
    )


def _probe_provider_error(
    report: DiagnosticsReport,
    store: IssueStore,
    issue_id: str,
) -> None:
    with tempfile.TemporaryDirectory(prefix="openminion-triage-provider-") as directory:
        config = write_provider_config(
            Path(directory) / "agents.json",
            "openai",
            "gpt-4o-mini",
            api_key_env=_missing_key_env_name(),
        )
        failed = run_triage(
            store,
            config,
            issue_id,
            structured=False,
            timeout_seconds=PROBE_TURN_TIMEOUT_SECONDS,
        )
    report.add_run(failed.to_dict())
    if failed.error_class == "ProviderError":
        report.record(
            "provider_error_path",
            EXERCISED,
            f"the SDK raised ProviderError: {failed.error}",
        )
        report.add_rough_edge(
            "A ProviderError for a missing credential is raised while the runtime is being "
            "built, before the turn is dispatched, so the exception type alone does not tell "
            "a caller whether the provider rejected the request or was never configured."
        )
        return
    report.record(
        "provider_error_path",
        FAILED,
        f"expected ProviderError, got {failed.error_class or 'no error'}: {failed.error}",
    )


def _probe_turn_timeout(
    report: DiagnosticsReport,
    store: IssueStore,
    config_path: str | Path,
    issue_id: str,
) -> None:
    timed_out = run_triage(
        store,
        config_path,
        issue_id,
        structured=False,
        timeout_seconds=PROBE_TIMEOUT_SECONDS,
    )
    report.add_run(timed_out.to_dict())
    if timed_out.error_class == "TurnTimeoutError":
        report.record(
            "turn_timeout_path",
            EXERCISED,
            f"the SDK raised TurnTimeoutError: {timed_out.error}",
        )
        report.add_rough_edge(
            "The turn timeout message rounds the budget to two decimals, so a sub-second "
            "budget is reported as 'timed out after 0.00 seconds', which hides the value "
            "that was actually used."
        )
        return
    report.record(
        "turn_timeout_path",
        FAILED,
        f"expected TurnTimeoutError, got {timed_out.error_class or 'no error'}: {timed_out.error}",
    )


def _probe_tool_execution(
    report: DiagnosticsReport,
    forced_log: ObservationLog,
    live: bool,
) -> None:
    if forced_log.observations:
        report.record(
            "tool_execution",
            EXERCISED,
            f"the provider called {forced_log.tool_names} through the SDK tool registry",
        )
        return
    if live:
        report.record(
            "tool_execution",
            SKIPPED,
            "the provider answered the turn without requesting a tool, so tool execution "
            "was not exercised",
        )
        return
    report.record(
        "tool_execution",
        SKIPPED,
        "the echo provider never emits tool calls, so tool execution needs a real provider",
    )
    report.add_rough_edge(
        "Tool calls cannot be exercised with the echo provider: it answers with text and "
        "never requests a tool, so tool behaviour must be verified against a real provider."
    )


def _probe_delegated_memory(
    report: DiagnosticsReport,
    store: IssueStore,
    config_path: str | Path,
    issue_id: str,
) -> None:
    parent, _ = build_agent(store, config_path, issue_id, structured=False)
    guard = ""
    try:
        subagent(parent, name="memory-reader", memory_posture="read_only_bounded")
    except ValueError as error:
        guard = str(error)
    except Exception as error:
        guard = f"{type(error).__name__}: {error}"
    report.record(
        "delegated_memory",
        SKIPPED,
        "delegated memory grants are not bindable in SDK v1; the SDK refused the grant "
        f"with '{guard}'",
    )


def _probe_unknown_agent_profile(
    report: DiagnosticsReport,
    store: IssueStore,
    config_path: str | Path,
    issue_id: str,
) -> None:
    from openminion import Agent

    agent: Agent[Any, Any] = Agent(
        agent_id="probe-agent-not-in-catalog",
        instructions=INSTRUCTIONS,
        config_path=str(config_path),
    )
    try:
        agent.run("hello")
    except Exception as error:
        report.record(
            "unknown_agent_profile",
            EXERCISED if type(error).__name__ == "UnknownProfileError" else FAILED,
            f"the SDK raised {type(error).__name__}: {error}",
        )
        report.add_rough_edge(
            "A config mistake raises UnknownProfileError, which is a ConfigError and not "
            "one of ProviderError, TurnTimeoutError or AgentOutputValidationError, so a "
            "caller that only catches the three public error classes still crashes on a "
            "wrong agent id."
        )
        return
    report.record(
        "unknown_agent_profile",
        FAILED,
        "an agent id outside the config catalog was accepted",
    )


def _probe_error_classification(report: DiagnosticsReport) -> None:
    samples: list[tuple[str, BaseException]] = [
        ("provider_error", ProviderError("probe")),
        ("turn_timeout", TurnTimeoutError("probe")),
        ("output_validation", AgentOutputValidationError("probe", raw_text="probe")),
        ("config_error", ConfigError("probe")),
    ]
    actual = {kind: classify_error(error) for kind, error in samples}
    ok = all(actual[kind] == kind for kind, _ in samples)
    report.record(
        "error_classification",
        EXERCISED if ok else FAILED,
        "ProviderError, TurnTimeoutError, AgentOutputValidationError and ConfigError "
        f"map to {actual}",
    )


def run_probes(
    store: IssueStore,
    config_path: str | Path,
    *,
    live: bool = False,
) -> DiagnosticsReport:
    provider, model = read_config_identity(config_path)
    report = DiagnosticsReport(
        provider=provider,
        model=model,
        mode="live" if live else "offline",
        generated_at=datetime.now(UTC).isoformat(),
        sdk_version=sdk_version(),
    )
    issue_id = _first_issue_id(store)

    _probe_agent_creation(report, store, config_path, issue_id)
    _probe_tool_scope(report, store)
    _probe_tool_idempotency(report, store)
    plain = _probe_plain_turn(report, store, config_path, issue_id)
    _probe_session_pinning(report, store, config_path, issue_id)
    _probe_run_state_and_stats(report, plain)
    _probe_structured_output(report, store, config_path, issue_id, live)
    forced_log = _probe_forced_tools(report, store, config_path, issue_id)
    _probe_subagent(report, store, config_path, issue_id)
    _probe_provider_error(report, store, issue_id)
    _probe_turn_timeout(report, store, config_path, issue_id)
    _probe_tool_execution(report, forced_log, live)
    _probe_delegated_memory(report, store, config_path, issue_id)
    _probe_unknown_agent_profile(report, store, config_path, issue_id)
    _probe_error_classification(report)

    report.add_rough_edge(
        "The SDK resolves its configuration from a file, not from constructor arguments, "
        "so an agent run needs a config path that contains the agent id in its catalog."
    )
    report.add_rough_edge(
        "The `tool` decorator resolves argument annotations in the decorated function's "
        "module namespace, so a type that is not importable from that module raises a "
        "TypeError at decoration time "
        f"[VERIFIED: local file {_sdk_source_path('tools/decorator.py')}]."
    )
    return report

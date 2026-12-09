from __future__ import annotations

import json
from dataclasses import dataclass, field
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
from typing import Any

from openminion import Agent, AgentOutputValidationError, ProviderError, TurnTimeoutError
from openminion.base.config import ConfigError

from .models import Issue, TriageDecision
from .observations import ObservationLog, ToolObservation
from .store import IssueStore
from .tools import ToolInput, build_tools, tool_names

AGENT_ID = "triage"

INSTRUCTIONS = (
    "You are a triage assistant for a software issue tracker. "
    "Call read_issue for the issue you are given, then answer with a TriageDecision "
    "that names the severity, the category, a one line summary, the next action, "
    "a confidence between 0 and 1 and the evidence you used. "
    "Never invent issue content that you did not read. "
    "Return the decision as one JSON object with the keys issue_id, severity, category, "
    "summary, next_action, confidence and evidence, where severity is low, medium, high "
    "or critical and evidence is a list of strings. Do not add prose or markdown. "
    "When the runtime asks for a task_update, send exactly one task_update in that "
    "response with operation start, expected_revision 0, a user_quote copied verbatim "
    "from the request, and set_conditions entries whose quote is copied verbatim from "
    "the request. Leave question_quote out unless the runtime asked a clarification "
    "question."
)

SDK_ERROR_CLASSES = (ProviderError, TurnTimeoutError, AgentOutputValidationError)
CONFIG_ERROR_CLASSES = (ConfigError,)


@dataclass
class TriageRun:
    issue_id: str
    text: str = ""
    decision: TriageDecision | None = None
    session_id: str | None = None
    run_id: str | None = None
    run_state: str | None = None
    stats: dict[str, Any] = field(default_factory=dict)
    error: str | None = None
    error_kind: str | None = None
    error_class: str | None = None
    tools: list[str] = field(default_factory=list)
    structured: bool = False
    provider: str = "unknown"
    model: str = "unknown"
    observations: list[ToolObservation] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "issue_id": self.issue_id,
            "text": self.text,
            "decision": self.decision.model_dump(mode="json") if self.decision else None,
            "session_id": self.session_id,
            "run_id": self.run_id,
            "run_state": self.run_state,
            "stats": self.stats,
            "error": self.error,
            "error_kind": self.error_kind,
            "error_class": self.error_class,
            "tools": self.tools,
            "structured": self.structured,
            "provider": self.provider,
            "model": self.model,
            "observations": [observation.to_dict() for observation in self.observations],
            "metadata": self.metadata,
        }


def sdk_version() -> str:
    try:
        return version("openminion")
    except PackageNotFoundError:
        return "unknown"


def classify_error(error: BaseException) -> str:
    if isinstance(error, AgentOutputValidationError):
        return "output_validation"
    if isinstance(error, TurnTimeoutError):
        return "turn_timeout"
    if isinstance(error, ProviderError):
        return "provider_error"
    if isinstance(error, ConfigError):
        return "config_error"
    return "unknown"


def read_config_identity(config_path: str | Path) -> tuple[str, str]:
    path = Path(config_path)
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return ("unknown", "unknown")
    if not isinstance(payload, dict):
        return ("unknown", "unknown")
    profiles = payload.get("agents")
    if not isinstance(profiles, dict):
        return ("unknown", "unknown")
    agent_id = str(payload.get("default_agent") or "").strip()
    if agent_id not in profiles:
        agent_id = sorted(profiles)[0] if profiles else ""
    profile = profiles.get(agent_id)
    provider = ""
    model = ""
    if isinstance(profile, dict):
        provider = str(profile.get("provider") or "").strip()
        model = str(profile.get("model") or "").strip()
    providers = payload.get("providers")
    if isinstance(providers, dict):
        entry = providers.get(provider)
        if isinstance(entry, dict):
            model = str(entry.get("model") or "").strip() or model
    if provider == "echo" and not model:
        model = "echo"
    return (provider or "unknown", model or "unknown")


def write_offline_config(
    path: str | Path,
    provider: str = "echo",
    model: str = "echo",
) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    payload: dict[str, Any] = {
        "agents": {
            AGENT_ID: {
                "name": AGENT_ID,
                "provider": provider,
                "default_channel": "console",
                "role": "",
                "system_prompt": "",
                "thinking": "",
            }
        },
        "default_agent": AGENT_ID,
        "runtime": {
            "memory_enabled": False,
            "telemetry_enabled": False,
            "daemon_auto_start": False,
            "process_mode": "inprocess",
        },
        "storage": {
            "backend": "sqlite",
            "path": str(target.parent / "state" / "openminion.db"),
        },
    }
    target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return target


def write_provider_config(
    path: str | Path,
    provider: str,
    model: str,
    *,
    api_key_env: str | None = None,
    base_url: str | None = None,
    extra: dict[str, Any] | None = None,
) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    provider_settings: dict[str, Any] = {"model": model}
    if api_key_env is not None:
        provider_settings["api_key_env"] = api_key_env
    if base_url is not None:
        provider_settings["base_url"] = base_url
    if extra:
        provider_settings.update(extra)
    payload: dict[str, Any] = {
        "agents": {
            AGENT_ID: {
                "name": AGENT_ID,
                "provider": provider,
                "default_channel": "console",
                "role": "",
                "system_prompt": "",
                "thinking": "",
            }
        },
        "default_agent": AGENT_ID,
        "providers": {provider: provider_settings},
        "runtime": {
            "memory_enabled": False,
            "telemetry_enabled": False,
            "daemon_auto_start": False,
            "process_mode": "inprocess",
        },
        "storage": {
            "backend": "sqlite",
            "path": str(target.parent / "state" / "openminion.db"),
        },
    }
    target.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return target


def build_agent(
    store: IssueStore,
    config_path: str | Path,
    issue_id: str,
    *,
    session_id: str | None = None,
    model: str | None = None,
    structured: bool = True,
    force_tools: bool = False,
    log: ObservationLog | None = None,
) -> tuple[Agent[Any, Any], list[str]]:
    tools: list[ToolInput] = build_tools(store, log)
    names = tool_names(tools)
    agent: Agent[Any, Any] = Agent(
        agent_id=AGENT_ID,
        instructions=INSTRUCTIONS,
        tools=tools,
        forced_tools=["read_issue"] if force_tools else None,
        session_id=session_id,
        model=model,
        config_path=str(config_path),
        output_type=TriageDecision if structured else None,
    )
    return agent, names


def issue_prompt(issue: Issue) -> str:
    return (
        f"Triage issue {issue.id}: {issue.title}. "
        f"Labels: {', '.join(issue.labels) if issue.labels else 'none'}. "
        "Read the issue first, then return the decision."
    )


def run_triage(
    store: IssueStore,
    config_path: str | Path,
    issue_id: str,
    *,
    session_id: str | None = None,
    model: str | None = None,
    structured: bool = True,
    force_tools: bool = False,
    timeout_seconds: float | None = None,
    log: ObservationLog | None = None,
) -> TriageRun:
    issue = store.require(issue_id)
    observation_log = log if log is not None else ObservationLog()
    agent, names = build_agent(
        store,
        config_path,
        issue_id,
        session_id=session_id,
        model=model,
        structured=structured,
        force_tools=force_tools,
        log=observation_log,
    )
    provider, configured_model = read_config_identity(config_path)
    run = TriageRun(
        issue_id=issue_id,
        tools=names,
        structured=structured,
        provider=provider,
        model=model or configured_model,
    )
    try:
        result = agent.run(
            issue_prompt(issue),
            session_id=session_id,
            timeout_seconds=timeout_seconds,
        )
    except (*SDK_ERROR_CLASSES, *CONFIG_ERROR_CLASSES) as error:
        run.error = str(error)
        run.error_kind = classify_error(error)
        run.error_class = type(error).__name__
        run.observations = observation_log.observations
        return run
    run.text = result.text
    run.session_id = result.session_id
    run.run_id = result.run_id
    run.run_state = result.run_state
    run.stats = dict(result.stats)
    run.metadata = _selected_metadata(result.metadata)
    run.observations = observation_log.observations
    if structured and isinstance(result.output, TriageDecision):
        run.decision = result.output
    return run


def _selected_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    wanted = (
        "provider",
        "model",
        "llm_calls_count",
        "tool_calls_count",
        "tool_loop_termination_reason",
        "brain_status",
        "finish_reason",
        "elapsed_ms",
    )
    selected: dict[str, Any] = {}
    for key in wanted:
        if key in metadata:
            selected[key] = metadata[key]
    return selected

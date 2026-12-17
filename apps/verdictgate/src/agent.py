"""Run the public OpenMinion Agent with a workspace-local Ollama provider."""

from __future__ import annotations

from contextlib import closing
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from typing import Literal
import urllib.request

from openminion import Agent, AgentRunResult, APIRuntime
from pydantic import Field

from .models import Decision, Schema, TOOL_NAMES
from .tools import ToolEvent, Workflow
from .verdict_client import NoRedirect

MODEL_TAGS = ("qwen2.5:3b", "qwen2.5:7b")
DEFAULT_PROVIDER_TIMEOUT = 150
DEFAULT_AGENT_TIMEOUT = 360
INSTRUCTIONS = (
    "You are VerdictGate, an unpaid x402 quote checker. Start with check_verdict_api_health. "
    "After each tool result, if next_tool is present, call exactly that tool with {}. "
    "If there is no next_tool and outcome is clear or hold, call record_precheck_review "
    "with only decision set to CLEAR or HOLD respectively. Make one tool call at a time. "
    "After the review tool says recorded is true, reply with the recorded decision word "
    "and append this OpenMinion completion marker on a new line: "
    '<finalization_status>{"status":"final_answer","reasoning":"Review recorded."}</finalization_status>'
)
REQUEST = (
    "First call check_verdict_api_health with {}. Follow each next_tool through the precheck "
    "and record the judgment before answering."
)


class NativeCall(Schema):
    id: str | None = None
    name: str
    argument_names: list[str] = Field(default_factory=list)
    decision: Decision | None = None


class ModelTurn(Schema):
    request_id: str
    provider_created_at: str | None
    latency_ms: int
    input_tokens: int | None
    output_tokens: int | None
    calls: list[NativeCall]
    text: str | None = None
    error: str | None = None


class AgentToolResult(Schema):
    call_id: str = Field(min_length=1)
    tool_name: str = Field(min_length=1)
    source: str
    ok: bool


class AgentTrace(Schema):
    session_id: str | None
    llm_calls: int = Field(ge=0)
    input_tokens: int = Field(ge=0)
    output_tokens: int = Field(ge=0)
    tool_results: list[AgentToolResult]

    def matches(self, run_id: str, events: list[ToolEvent]) -> bool:
        native = [tool for tool in self.tool_results if tool.ok and tool.source == "native"]
        delivered = iter(tool.tool_name for tool in native)
        return (
            self.session_id == run_id and self.llm_calls > 0 and self.output_tokens > 0
            and len({tool.call_id for tool in native}) == len(native)
            and all(event.name in delivered for event in events
                    if event.disposition in {"observed", "accepted"})
        )


class Execution(Schema):
    mode: Literal["agent", "demo"]
    state: Literal["completed", "failed"] = "failed"
    provider: Literal["ollama"] | None = None
    model: str | None = None
    ollama_version: str | None = None
    model_digest: str | None = Field(default=None, pattern=r"^[0-9a-f]{64}$")
    sdk_interface: Literal["Agent", "LLMCTL"] | None = None
    turns: list[ModelTurn] = Field(default_factory=list, max_length=7)
    sdk_run_id: str | None = None
    sdk_run_state: str | None = None
    agent_trace: AgentTrace | None = None
    model_reply: str | None = None
    model_decision: Decision | None = None
    error: str | None = None


def local_ollama(origin: str, model: str) -> tuple[str, str]:
    match = re.fullmatch(r"http://127\.0\.0\.1:([0-9]{1,5})", origin)
    if not match or not 1 <= int(match[1]) <= 65_535:
        raise ValueError("Ollama URL must be http://127.0.0.1:<port>.")
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), NoRedirect)
    with opener.open(origin + "/api/version", timeout=5) as response:
        version = json.loads(response.read(16_384))["version"]
    with opener.open(origin + "/api/tags", timeout=5) as response:
        tags = json.loads(response.read(262_144))["models"]
    for tag in tags:
        if tag.get("name") == model and re.fullmatch(r"[0-9a-f]{64}", tag.get("digest", "")):
            return str(version), tag["digest"]
    raise ValueError(f"Local Ollama does not have {model}.")


def _config(origin: str, model: str, provider_timeout: int, agent_timeout: int) -> dict:
    return {
        "default_agent": "verdictgate",
        "agents": {"verdictgate": {
            "name": "verdictgate", "provider": "ollama", "default_channel": "console",
        }},
        "enabled_channels": ["console"],
        "enabled_plugins": [],
        "providers": {"ollama": {
            "model": model, "base_url": origin, "tool_call_strategy": "native",
            "timeout_seconds": provider_timeout, "http_connection_reuse_enabled": False,
            "api_key_env": "VERDICTGATE_DISABLED_OLLAMA_KEY",
        }},
        "runtime": {
            "log_level": "WARNING", "memory_enabled": False, "telemetry_enabled": False,
            "agent_loop_max_steps": 12, "provider_retry_max_attempts": 1,
            "brain_turn_timeout_seconds": agent_timeout,
            "session_archive_enabled": False, "daemon_auto_start": False,
            "tool_schema_shortlisting_enabled": False,
        },
    }


def _trace(result: AgentRunResult[str]) -> AgentTrace:
    tool_results = json.loads(result.metadata.get("tool_results", "[]"))
    return AgentTrace(
        session_id=result.session_id,
        llm_calls=result.stats.get("llm_calls", 0),
        input_tokens=result.stats.get("input_tokens", 0),
        output_tokens=result.stats.get("output_tokens", 0),
        tool_results=[
            AgentToolResult(
                call_id=tool["call_id"], tool_name=tool["tool_name"], source=tool["source"], ok=tool["ok"],
            ) for tool in tool_results
        ],
    )


def run_model(
    workflow: Workflow, execution: Execution, run_id: str, origin: str,
    provider_timeout: int, agent_timeout: int,
) -> None:
    assert execution.model is not None
    execution.sdk_interface = "Agent"
    execution.ollama_version, execution.model_digest = local_ollama(origin, execution.model)
    for env_key in ("NO_PROXY", "no_proxy"):
        entries = os.environ.get(env_key, "").split(",")
        existing = [entry.strip() for entry in entries if entry.strip() and "[" not in entry]
        os.environ[env_key] = ",".join(dict.fromkeys([*existing, "127.0.0.1", "localhost"]))
    os.environ.pop("VERDICTGATE_DISABLED_OLLAMA_KEY", None)
    os.environ.pop("OLLAMA_API_KEY", None)

    with TemporaryDirectory(dir=Path.cwd(), prefix=".verdictgate-agent-") as directory:
        home = Path(directory)
        path = home / "agents.json"
        path.write_text(json.dumps(_config(origin, execution.model, provider_timeout, agent_timeout)))
        with closing(APIRuntime.from_config_path(str(path), home_root=home, data_root=home / "data")) as runtime:
            with Agent(
                runtime=runtime, agent_id="verdictgate", instructions=INSTRUCTIONS,
                tools=workflow.tools(), forced_tools=[TOOL_NAMES["health"]], session_id=run_id,
            ) as agent:
                result = agent.run(REQUEST, timeout_seconds=agent_timeout)

    execution.sdk_run_id = result.run_id
    execution.sdk_run_state = result.run_state
    execution.model_reply = result.text.strip()[:1200] or None
    execution.model_decision = workflow.decision
    execution.agent_trace = _trace(result)
    if result.run_state != "completed" or not result.run_id or result.metadata.get("error_code"):
        execution.error = "OpenMinion Agent did not report a completed run."
    elif workflow.gate.next_step is not None:
        execution.error = f"Model stopped before calling {TOOL_NAMES[workflow.gate.next_step]}."
    elif not workflow.decision:
        execution.error = "Model did not record a matching CLEAR or HOLD judgment."
    elif not execution.model_reply or not execution.agent_trace.matches(run_id, workflow.events):
        execution.error = "OpenMinion Agent returned incomplete model or tool evidence."
    else:
        execution.state = "completed"

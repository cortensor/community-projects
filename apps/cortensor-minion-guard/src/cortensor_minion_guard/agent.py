"""OpenMinion SDK orchestration for autonomous repo & endpoint pre-flight checks."""

from __future__ import annotations

import logging
from collections.abc import Callable
from typing import Any, Literal

from openminion import Agent, AgentOutputValidationError, AgentRunResult, ProviderError
from openminion.api.runtime import APIRuntime
from pydantic import BaseModel, Field, ValidationError

logger = logging.getLogger(__name__)

from .tools import (
    inspect_git_workspace,
    probe_inference_endpoint,
    scan_working_tree_secrets,
    write_preflight_report,
)


class CheckFinding(BaseModel):
    """One verified diagnostic check returned by the agent."""

    check: str = Field(description="Short check identifier, e.g. git_workspace or endpoint")
    passed: bool = Field(description="Whether the check passed")
    detail: str = Field(description="Concrete finding from tool output")


class PreflightVerdict(BaseModel):
    """Structured pre-flight verdict emitted by the OpenMinion agent."""

    verdict: Literal["READY", "NEEDS_WORK", "BLOCKED"]
    risk_level: Literal["low", "medium", "high"]
    summary: str = Field(description="Concise 1-2 sentence release/node readiness summary")
    checks: list[CheckFinding] = Field(default_factory=list)
    blockers: list[str] = Field(default_factory=list)
    next_actions: list[str] = Field(default_factory=list)


_INSTRUCTIONS = """You are Cortensor Minion Guard, a release and node pre-flight verifier.
Run each required tool AT MOST ONCE (never repeat a tool call with the same arguments):
1. Call `inspect_git_workspace` on the target repo path once.
2. Call `scan_working_tree_secrets` on the target repo path once.
3. Call `probe_inference_endpoint` on the target inference endpoint URL once.
4. Only if explicitly requested, call `write_preflight_report` once.

After the tools return, summarize the exact branch, dirty file count, secret scan findings count, endpoint HTTP status and latency in ms, and whether the repo is READY, NEEDS_WORK, or BLOCKED."""


def build_approval_callback(*, allow_report_write: bool) -> Callable[[str, dict[str, Any], str], bool]:
    """Return a scoped approval callback permitting only `write_preflight_report` when enabled."""

    def _approve(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        del args, approval_id
        return allow_report_write and tool_name == "write_preflight_report"

    return _approve


_FORMATTER_INSTRUCTIONS = """You are a JSON formatter. Output ONLY one valid JSON object matching this exact schema (no markdown fences, no prose):
{"verdict": "READY" | "NEEDS_WORK" | "BLOCKED", "risk_level": "low" | "medium" | "high", "summary": "<string>", "checks": [{"check": "<string>", "passed": true, "detail": "<string>"}], "blockers": ["<string>"], "next_actions": ["<string>"]}"""


def run_preflight(
    *,
    repo_path: str = ".",
    endpoint_url: str = "http://127.0.0.1:11434/api/tags",
    agent_id: str | None = None,
    config_path: str | None = None,
    runtime: APIRuntime | Any | None = None,
    save_report: bool = False,
    timeout_seconds: float = 240.0,
    session_id: str = "cortensor-minion-guard",
    on_delta: Callable[[object], None] | None = None,
) -> AgentRunResult[PreflightVerdict]:
    """Execute one OpenMinion pre-flight run and return the validated `PreflightVerdict`.

    Stage 1 runs the tool-using `Agent` (with `ActionPolicy` + `approval_callback`).
    Stage 2 formats the grounded report through a schema-only `Agent(output_type=PreflightVerdict)`
    so providers like Ollama receive the native JSON schema `format` parameter (which
    OpenMinion 0.1.26 only enables when no custom `@tool`s are attached).
    """
    tools = [
        inspect_git_workspace,
        scan_working_tree_secrets,
        probe_inference_endpoint,
    ]
    if save_report:
        tools.append(write_preflight_report)

    prompt = (
        f"Run a pre-flight check on repository path {repo_path!r} "
        f"and inference endpoint {endpoint_url!r}."
    )
    if save_report:
        prompt += (
            f" You are explicitly requested and authorized to persist the report now: "
            f"call `write_preflight_report` with repo_path={repo_path!r} and markdown_body."
        )

    base_kwargs: dict[str, Any] = {"session_id": session_id}
    if runtime is not None:
        base_kwargs["runtime"] = runtime
    else:
        base_kwargs["agent_id"] = agent_id
        base_kwargs["config_path"] = config_path

    approval_cb = build_approval_callback(allow_report_write=save_report)
    with Agent(
        instructions=_INSTRUCTIONS,
        tools=tools,
        forced_tools=["inspect_git_workspace"],
        **base_kwargs,
    ) as tool_agent:
        if on_delta is not None:
            tool_result = tool_agent.run_stream(
                prompt,
                on_delta=on_delta,
                timeout_seconds=timeout_seconds,
                approval_callback=approval_cb,
            )
        else:
            tool_result = tool_agent.run(
                prompt,
                timeout_seconds=timeout_seconds,
                approval_callback=approval_cb,
            )

    # Fast-path if the tool-using turn already emitted valid PreflightVerdict JSON.
    try:
        parsed = PreflightVerdict.model_validate_json(tool_result.text)
        return AgentRunResult(
            output=parsed,
            text=tool_result.text,
            raw=tool_result.raw,
            id=tool_result.id,
            session_id=tool_result.session_id,
            run_id=tool_result.run_id,
            run_state=tool_result.run_state,
            metadata=tool_result.metadata,
            stats=tool_result.stats,
            thread_id=tool_result.thread_id,
        )
    except ValidationError as exc:
        logger.debug("Stage 1 output was not direct PreflightVerdict JSON: %s", exc)

    format_kwargs = dict(base_kwargs)
    format_kwargs["session_id"] = f"{session_id}-format"
    format_prompt = (
        "Convert the pre-flight report below into ONE JSON object with these EXACT top-level keys "
        "(do NOT use keys like agent, branch, details, or pre_flight_status):\n"
        '{"verdict": "READY" | "NEEDS_WORK" | "BLOCKED", '
        '"risk_level": "low" | "medium" | "high", '
        '"summary": "<1-2 sentence summary>", '
        '"checks": [{"check": "git_workspace", "passed": true, "detail": "..."}, '
        '{"check": "secrets_scan", "passed": true, "detail": "..."}, '
        '{"check": "inference_endpoint", "passed": true, "detail": "..."}], '
        '"blockers": [], '
        '"next_actions": []}\n\n'
        f"Verified report:\n{tool_result.text}"
    )
    with Agent(
        instructions=_FORMATTER_INSTRUCTIONS,
        output_type=PreflightVerdict,
        **format_kwargs,
    ) as format_agent:
        try:
            return format_agent.run(format_prompt, timeout_seconds=timeout_seconds)
        except AgentOutputValidationError as exc:
            logger.debug("Retrying Stage 2 formatting after validation error: %s", exc)
            retry_prompt = (
                "Fix the JSON validation errors below and return ONLY valid JSON.\n"
                f"Validation errors: {exc}\n"
                "Rules: verdict MUST be one of READY, NEEDS_WORK, BLOCKED; "
                "risk_level MUST be one of low, medium, high; "
                "checks[].detail MUST be a plain string; "
                "blockers and next_actions MUST be arrays of plain strings (not objects).\n\n"
                f"Previous invalid JSON:\n{exc.raw_text}\n\n"
                f"Verified report:\n{tool_result.text}"
            )
            return format_agent.run(retry_prompt, timeout_seconds=timeout_seconds)


__all__ = [
    "AgentOutputValidationError",
    "CheckFinding",
    "PreflightVerdict",
    "ProviderError",
    "build_approval_callback",
    "run_preflight",
]

"""OpenMinion 0.1 Repository Health & Release Triage Agent."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from openminion import Agent, APIRuntime, OpenMinionConfig, ProviderError

from .tools import inspect_manifests, scan_code_risks, scan_repository_layout


class ReleaseTriageReport(BaseModel):
    """Structured release-readiness assessment produced by the OpenMinion agent."""

    project_name: str = Field(..., description="Short project/directory name")
    readiness_grade: Literal["READY", "NEEDS_FIXES", "BLOCKED"] = Field(
        ..., description="Overall release readiness grade"
    )
    score: int = Field(..., ge=0, le=100, description="0-100 release health score")
    strengths: list[str] = Field(default_factory=list, description="Verified positive findings")
    risks_and_gaps: list[str] = Field(
        default_factory=list, description="Security, testing, or documentation gaps"
    )
    recommended_actions: list[str] = Field(
        default_factory=list, description="Concrete prioritized next actions"
    )
    executive_summary: str = Field(..., description="Concise 2-3 sentence summary")


SYSTEM_INSTRUCTIONS = (
    "You are a Release Triage Agent. Call scan_repository_layout, scan_code_risks, "
    "and inspect_manifests on the requested directory, then return a concise JSON summary "
    "with project_name, readiness_grade (READY, NEEDS_FIXES, or BLOCKED), score (0-100), "
    "strengths, risks_and_gaps, recommended_actions, and executive_summary."
)

SAFE_READONLY_TOOLS = {"scan_repository_layout", "scan_code_risks", "inspect_manifests"}


def build_agent(
    config_path: Path,
    model: str | None = None,
    session_id: str | None = None,
    use_structured_output: bool = True,
) -> tuple[APIRuntime, Agent]:
    """Create a configured APIRuntime and declarative OpenMinion Agent."""
    runtime = APIRuntime.from_config_path(str(config_path), logging_mode="interactive")
    agent = Agent(
        name="release-triage-agent",
        instructions=SYSTEM_INSTRUCTIONS,
        runtime=runtime,
        model=model,
        tools=[scan_repository_layout, scan_code_risks, inspect_manifests],
        output_type=ReleaseTriageReport if use_structured_output else None,
        session_id=session_id,
    )
    return runtime, agent


def parse_or_fallback_report(text: str, project_name: str) -> dict | None:
    """Extract JSON matching ReleaseTriageReport if the model emitted JSON (stripping console prefix)."""
    cleaned = text.strip()
    if cleaned.startswith("openminion:"):
        cleaned = cleaned[len("openminion:") :].strip()
    start = cleaned.find("{")
    end = cleaned.rfind("}")
    if start != -1 and end > start:
        try:
            validated = ReleaseTriageReport.model_validate_json(cleaned[start : end + 1])
            return validated.model_dump()
        except Exception:
            pass
    return None


def run_triage(
    target_dir: str,
    config_path: Path,
    model: str | None = None,
    session_id: str | None = None,
    structured: bool = False,
) -> dict:
    """Execute one real OpenMinion agent triage workflow against `target_dir`."""
    resolved_target = str(Path(target_dir).resolve())
    runtime, agent = build_agent(
        config_path=config_path,
        model=model,
        session_id=session_id,
        use_structured_output=structured,
    )
    try:
        diagnostics = runtime.capability_runtime_diagnostics()
        policy_approvals: list[dict] = []

        def approve_readonly_tools(tool_name: str, tool_args: dict, reason: str) -> bool:
            allowed = tool_name in SAFE_READONLY_TOOLS
            policy_approvals.append(
                {"tool": tool_name, "args": tool_args, "reason": reason, "approved": allowed}
            )
            return allowed

        prompt = f"Audit {resolved_target} using scan_repository_layout, scan_code_risks, and inspect_manifests."
        result = agent.run(prompt, timeout_seconds=180.0, approval_callback=approve_readonly_tools)
        output_payload = (
            result.output.model_dump()
            if isinstance(result.output, BaseModel)
            else parse_or_fallback_report(result.text, Path(resolved_target).name) or result.output
        )
        profile = runtime.config.agents.get("openminion") if isinstance(runtime.config.agents, dict) else None
        return {
            "target": resolved_target,
            "run_id": result.run_id,
            "run_state": result.run_state,
            "session_id": result.session_id,
            "stats": result.stats,
            "policy_approvals": policy_approvals,
            "diagnostics_summary": {
                "provider": getattr(profile, "provider", "unknown"),
                "model": model or getattr(getattr(runtime.config.providers, "ollama", None), "model", "unknown"),
                "capability_keys": list(diagnostics.keys()) if isinstance(diagnostics, dict) else [],
            },
            "output": output_payload,
            "text": result.text,
            "raw_keys": list(result.raw.keys()) if isinstance(result.raw, dict) else [],
        }
    finally:
        runtime.close()


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="OpenMinion 0.1 Repository Health & Release Triage Agent"
    )
    parser.add_argument("target", help="Target repository directory to audit")
    parser.add_argument(
        "--config",
        default=".openminion/agents.json",
        help="Path to OpenMinion agents.json config",
    )
    parser.add_argument("--model", default=None, help="Override configured LLM model name")
    parser.add_argument("--session", default=None, help="Optional OpenMinion session ID")
    parser.add_argument(
        "--strict-output-type",
        action="store_true",
        help="Enable OpenMinion Agent(output_type=ReleaseTriageReport) strict JSON coercion",
    )
    parser.add_argument("--out", default=None, help="Optional path to write JSON report")
    args = parser.parse_args(argv)

    try:
        report = run_triage(
            target_dir=args.target,
            config_path=Path(args.config).resolve(),
            model=args.model,
            session_id=args.session,
            structured=args.strict_output_type,
        )
    except ProviderError as exc:
        print(f"ProviderError: {exc}", file=sys.stderr)
        return 2

    rendered = json.dumps(report, indent=2, ensure_ascii=False, default=str)
    if args.out:
        Path(args.out).write_text(rendered, encoding="utf-8")
    print(rendered)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

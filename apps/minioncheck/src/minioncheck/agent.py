"""OpenMinion Agent orchestration: tools, structured output, streaming, sessions, and subagent."""

from __future__ import annotations

from typing import Any

from openminion import (
    Agent,
    AgentOutputValidationError,
    ProviderError,
    TurnTimeoutError,
    subagent,
)

from minioncheck.models import TriageReport
from minioncheck.tools import (
    check_secret_hygiene,
    check_submission_checklist,
    run_pytest_suite,
    scan_repository_structure,
)

SYSTEM_INSTRUCTIONS = """You are MinionCheck, a Cortensor Hackathon #5 & OpenMinion readiness auditor.
Always inspect the target repository by calling the provided tools:
1. scan_repository_structure
2. check_secret_hygiene
3. check_submission_checklist
4. run_pytest_suite

Base every finding strictly on observed tool output. Never invent file names, test results, or metrics.
Respond ONLY with a single valid JSON object (no markdown prose or headings). ALL top-level keys below are REQUIRED:
{
  "repo_name": "string",
  "overall_status": "READY" | "NEEDS_FIXES" | "BLOCKED",
  "readiness_score": 0-100,
  "findings": [
    {"category": "structure" | "security" | "checklist" | "tests", "severity": "pass" | "info" | "warning" | "blocker", "message": "string", "recommendation": "string"}
  ],
  "recommended_actions": ["string"],
  "summary": "string"
}"""

AUDIT_TOOLS = [
    scan_repository_structure,
    check_secret_hygiene,
    check_submission_checklist,
    run_pytest_suite,
]


def _default_progress(event: dict[str, Any]) -> None:
    kind = event.get("kind") or event.get("type") or "progress"
    tool_name = event.get("tool_name") or event.get("name")
    if tool_name:
        print(f"  [{kind}] tool={tool_name}")
    elif kind in {"tool_call", "tool_result", "turn_start", "turn_end", "status"}:
        print(f"  [{kind}]")


def run_audit(
    repo_path: str,
    *,
    agent_id: str | None = None,
    session_id: str = "minioncheck-audit",
    stream: bool = True,
    deep_security: bool = False,
) -> TriageReport:
    """Run a structured readiness audit on repo_path using OpenMinion Agent."""
    with Agent(
        name="minioncheck_auditor",
        agent_id=agent_id,
        instructions=SYSTEM_INSTRUCTIONS,
        tools=AUDIT_TOOLS,
        forced_tools=["scan_repository_structure"],
        output_type=TriageReport,
        session_id=session_id,
    ) as agent:
        prompt = f"Audit the repository at '{repo_path}' for Cortensor Hackathon #5 readiness."
        if stream:
            result = agent.run_stream(prompt, on_delta=_default_progress)
        else:
            result = agent.run(prompt)

        report: TriageReport = result.output

        if deep_security:
            reviewer = subagent(
                agent,
                name="security_reviewer",
                instructions=(
                    "Call check_secret_hygiene on the repository and summarize any security risks "
                    "or confirm secret hygiene in two concise sentences."
                ),
                tools=[check_secret_hygiene],
                timeout_seconds=90,
            )
            sec_note = reviewer.run(f"Verify secret hygiene for '{repo_path}'.").text.strip()
            if sec_note:
                report.summary = f"{report.summary}\n\n[Deep Security Subagent]: {sec_note}"

        return report


def run_followup(
    question: str,
    *,
    agent_id: str | None = None,
    session_id: str = "minioncheck-audit",
) -> str:
    """Ask a follow-up question on the same durable OpenMinion session."""
    with Agent(
        name="minioncheck_followup",
        agent_id=agent_id,
        instructions="Answer concisely using the existing audit session context.",
        tools=AUDIT_TOOLS,
        session_id=session_id,
    ) as agent:
        return agent.run(question).text


__all__ = [
    "AgentOutputValidationError",
    "ProviderError",
    "TurnTimeoutError",
    "run_audit",
    "run_followup",
]

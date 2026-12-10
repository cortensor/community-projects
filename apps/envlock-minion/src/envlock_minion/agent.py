"""OpenMinion 0.1.25 Agent workflow for EnvLock Minion."""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openminion import Agent, AgentOutputValidationError, ProviderError, TurnTimeoutError, tool

from envlock_minion.scanner import (
    apply_remediation_to_disk,
    build_remediation_plan,
    scan_repository,
)


@tool(min_scope="READ_ONLY", idempotent=True, tags=("security", "env"))
def scan_env_hygiene(repo_path: str) -> str:
    """Scan a repository for .env gitignore exposure, leaked credentials, and .env.example drift."""
    return json.dumps(scan_repository(repo_path), indent=2)


@tool(min_scope="READ_ONLY", idempotent=True, tags=("security", "plan"))
def plan_env_remediation(repo_path: str) -> str:
    """Build a non-destructive remediation plan for .gitignore and .env.example without editing disk."""
    return json.dumps(build_remediation_plan(repo_path), indent=2)


@tool(min_scope="WRITE_SAFE", dangerous=True, idempotent=False, tags=("security", "write"))
def apply_env_remediation(repo_path: str, patch_gitignore: bool = True, rewrite_example: bool = True) -> str:
    """Write safe .gitignore rules and a scrubbed .env.example file. Requires explicit approval."""
    return json.dumps(
        apply_remediation_to_disk(
            repo_path,
            patch_gitignore=patch_gitignore,
            rewrite_example=rewrite_example,
        ),
        indent=2,
    )


@dataclass
class ApprovalRecord:
    tool_name: str
    args: dict[str, Any]
    approval_id: str
    approved: bool


@dataclass
class AuditRunEvidence:
    mode: str
    repo_path: str
    model: str | None
    session_id: str
    duration_seconds: float
    pre_scan: dict[str, Any]
    post_scan: dict[str, Any]
    agent_text: str
    run_id: str | None
    run_state: str | None
    approval_events: list[dict[str, Any]] = field(default_factory=list)
    session_check: dict[str, Any] | None = None
    error: str | None = None


def run_envlock_audit(
    repo_path: str | Path,
    *,
    apply: bool = False,
    agent_id: str | None = None,
    model: str | None = None,
    session_id: str | None = None,
    timeout_seconds: float = 90.0,
    check_sessions: bool = False,
) -> AuditRunEvidence:
    """Run a real model-backed OpenMinion Agent audit with explicit approval_callback gating."""
    resolved = str(Path(repo_path).resolve())
    sid = session_id or f"envlock-{'apply' if apply else 'dryrun'}-{int(time.time())}"
    pre_scan = scan_repository(resolved)
    approval_events: list[ApprovalRecord] = []

    def approval_callback(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        decision = bool(apply)
        approval_events.append(
            ApprovalRecord(
                tool_name=tool_name,
                args=dict(args),
                approval_id=approval_id,
                approved=decision,
            )
        )
        return decision

    instructions = (
        "You are EnvLock Minion, a concise repository secret-hygiene auditor. "
        "Always inspect the repository using scan_env_hygiene and plan_env_remediation first. "
        "Never print raw secret values. Summarize the hygiene score, critical findings, "
        "and whether remediation was applied or blocked."
    )

    tools = [scan_env_hygiene, plan_env_remediation, apply_env_remediation]
    forced = ["apply_env_remediation"]

    prompt = (
        f"Target repository: '{resolved}'. "
        f"Pre-scan found {pre_scan['finding_count']} findings (score {pre_scan['hygiene_score']}/100, "
        f"gitignore_covers_env={pre_scan['gitignore_covers_env']}). "
        f"Call apply_env_remediation(repo_path='{resolved}') now to patch .gitignore and rewrite a scrubbed .env.example, "
        "then summarize in 2 sentences whether remediation was applied or denied."
    )

    started = time.monotonic()
    agent_text = ""
    run_id: str | None = None
    run_state: str | None = None
    error_msg: str | None = None
    session_check: dict[str, Any] | None = None

    try:
        with Agent(
            agent_id=agent_id,
            model=model,
            instructions=instructions,
            tools=tools,
            forced_tools=forced,
            session_id=sid,
            name="envlock-minion",
        ) as agent:
            res = agent.run(
                prompt,
                session_id=sid,
                timeout_seconds=timeout_seconds,
                approval_callback=approval_callback,
            )
            agent_text = res.text or str(res.output or "")
            run_id = res.run_id
            run_state = str(res.run_state)

            if check_sessions:
                followup = agent.run(
                    "In one sentence, what repository path did you just audit?",
                    session_id=sid,
                    timeout_seconds=timeout_seconds,
                )
                isolated = agent.run(
                    "In one sentence, what repository path did you just audit?",
                    session_id=f"{sid}-isolated",
                    timeout_seconds=timeout_seconds,
                )
                session_check = {
                    "same_session_id": sid,
                    "same_session_reply": followup.text,
                    "isolated_session_id": f"{sid}-isolated",
                    "isolated_session_reply": isolated.text,
                }
    except (ProviderError, TurnTimeoutError, AgentOutputValidationError) as exc:
        error_msg = f"{type(exc).__name__}: {exc}"

    elapsed = round(time.monotonic() - started, 3)
    post_scan = scan_repository(resolved)

    return AuditRunEvidence(
        mode="apply" if apply else "dry-run",
        repo_path=resolved,
        model=model,
        session_id=sid,
        duration_seconds=elapsed,
        pre_scan=pre_scan,
        post_scan=post_scan,
        agent_text=agent_text,
        run_id=run_id,
        run_state=run_state,
        approval_events=[
            {
                "tool_name": e.tool_name,
                "args": e.args,
                "approval_id": e.approval_id,
                "approved": e.approved,
            }
            for e in approval_events
        ],
        session_check=session_check,
        error=error_msg,
    )

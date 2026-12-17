"""OpenMinion 0.1 SDK orchestrator for Minion Sentinel."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from uuid import uuid4

from openminion import (
    APIRuntime,
    Agent,
    AgentOutputValidationError,
    ProviderError,
    TurnTimeoutError,
    subagent,
)
from openminion.api import TurnChunk, TurnResponse

from minion_sentinel.memory_store import (
    default_memory_path,
    load_prior_repo_findings,
    record_audit_memory,
)
from minion_sentinel.models import (
    AuditReport,
    DiagnosticsRecord,
    SubagentVerification,
)
from minion_sentinel.scanner import resolve_repo_root
from minion_sentinel.tools import READ_ONLY_AUDIT_TOOLS, make_write_audit_tool


ApprovalMode = str  # "prompt" | "allow_once" | "deny" | "pause"


@dataclass
class AuditOptions:
    """Options controlling one repeatable Minion Sentinel audit run."""

    repo_path: Path
    base_ref: str = "HEAD"
    config_path: str | None = None
    agent_id: str | None = None
    model: str | None = None
    session_id: str = field(default_factory=lambda: f"sentinel-{uuid4().hex[:10]}")
    resume: bool = False
    thread_id: str | None = None
    write_report: bool = False
    approval_mode: ApprovalMode = "prompt"
    verify_with_subagent: bool = True
    stream_executive_summary: bool = True
    timeout_seconds: float = 180.0
    state_dir: Path | None = None
    skill_path: Path | None = None


@dataclass
class AuditRunBundle:
    """Full output of one Minion Sentinel run: typed report + OpenMinion diagnostics."""

    report: AuditReport
    diagnostics: DiagnosticsRecord
    markdown_report: str
    write_turn_text: str | None = None
    streamed_summary: str | None = None
    diagnostics_path: Path | None = None


def _extract_json_object(text: str) -> str | None:
    """Extract the first balanced JSON object from prose or markdown fences."""
    decoder = json.JSONDecoder()
    for start, ch in enumerate(text):
        if ch != "{":
            continue
        try:
            obj, end = decoder.raw_decode(text[start:])
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict):
            return text[start : start + end]
    return None


def _coerce_subagent_verification(raw_text: str) -> SubagentVerification:
    """Parse SubagentVerification JSON when present, or wrap judge prose cleanly."""
    candidate = _extract_json_object(raw_text)
    if candidate:
        try:
            return SubagentVerification.model_validate_json(candidate)
        except Exception:
            pass
    lowered = raw_text.lower()
    verified = not any(tok in lowered for tok in ("not verified", "unverified", "failed verification", "contradict"))
    return SubagentVerification(
        verified=verified,
        checked_claims=["verifier-subagent-prose-summary"],
        gaps=[],
        notes=raw_text.strip(),
    )


def load_skill_procedure(skill_path: Path | None, repo_root: Path) -> str:
    """Load the Cortensor Hackathon audit SKILL.md procedure if present."""
    candidates = []
    if skill_path is not None:
        candidates.append(skill_path)
    candidates.extend(
        [
            repo_root / ".agents" / "skills" / "cortensor-audit" / "SKILL.md",
            Path(__file__).resolve().parents[2]
            / ".agents"
            / "skills"
            / "cortensor-audit"
            / "SKILL.md",
        ]
    )
    for candidate in candidates:
        if candidate.is_file():
            return candidate.read_text(encoding="utf-8", errors="replace").strip()
    return ""


def render_markdown_report(
    report: AuditReport,
    diagnostics: DiagnosticsRecord,
) -> str:
    """Render a human-readable RELEASE_AUDIT.md from structured AuditReport + diagnostics."""
    lines = [
        f"# Release & PR Audit: `{report.repo_name}`",
        "",
        f"- **Verdict:** `{report.verdict}`",
        f"- **Session ID:** `{diagnostics.session_id}`",
        f"- **Trace ID:** `{diagnostics.trace_id or 'n/a'}`",
        f"- **Run ID:** `{diagnostics.run_id or 'n/a'}`",
        f"- **Thread ID:** `{diagnostics.thread_id or 'n/a'}`",
        "",
        "## Summary",
        "",
        report.summary,
        "",
        "## Checks Passed",
        "",
    ]
    if report.checks_passed:
        lines.extend(f"- [x] {item}" for item in report.checks_passed)
    else:
        lines.append("- None recorded")

    lines.extend(["", "## Checks Failed", ""])
    if report.checks_failed:
        lines.extend(f"- [ ] {item}" for item in report.checks_failed)
    else:
        lines.append("- None")

    lines.extend(["", "## Findings", ""])
    if not report.findings:
        lines.append("No blocking or notable issues reported.")
    else:
        for finding in report.findings:
            lines.extend(
                [
                    f"### [{finding.severity.upper()}] `{finding.file_path}` ({finding.category})",
                    f"- **Issue:** {finding.summary}",
                    f"- **Fix:** {finding.recommendation}",
                    "",
                ]
            )

    if diagnostics.subagent_verification is not None:
        ver = diagnostics.subagent_verification
        lines.extend(
            [
                "## Independent Subagent Verification",
                "",
                f"- **Verified:** `{ver.verified}`",
                f"- **Checked claims:** {', '.join(ver.checked_claims) or 'none'}",
                f"- **Gaps:** {', '.join(ver.gaps) or 'none'}",
                f"- **Notes:** {ver.notes or 'n/a'}",
                "",
            ]
        )

    lines.extend(["## Recommended Next Steps", ""])
    if report.recommended_next_steps:
        lines.extend(
            f"{idx}. {step}"
            for idx, step in enumerate(report.recommended_next_steps, start=1)
        )
    else:
        lines.append("1. Proceed with submission checks.")
    return "\n".join(lines).rstrip() + "\n"


def _make_approval_callback(
    mode: ApprovalMode,
    *,
    events: list[dict[str, str]],
    prompt_fn: Callable[[str], str] | None = None,
) -> Callable[[str, dict[str, Any], str], bool] | None:
    """Create an OpenMinion approval_callback for policy-gated write tools."""
    if mode == "pause":
        return None
    consumed = False

    def decide(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        nonlocal consumed
        if tool_name != "write_audit_report":
            events.append(
                {"approval_id": approval_id, "tool": tool_name, "decision": "deny_unexpected"}
            )
            return False
        if mode == "deny":
            events.append({"approval_id": approval_id, "tool": tool_name, "decision": "deny"})
            return False
        if mode == "allow_once":
            if consumed:
                events.append(
                    {"approval_id": approval_id, "tool": tool_name, "decision": "deny_reused"}
                )
                return False
            consumed = True
            events.append(
                {"approval_id": approval_id, "tool": tool_name, "decision": "allow_once"}
            )
            return True
        # Interactive prompt mode
        ask = prompt_fn or input
        target_name = args.get("filename", "RELEASE_AUDIT.md")
        answer = ask(
            f"[OpenMinion Policy Gate] Allow '{tool_name}' to write '{target_name}' "
            f"(approval_id={approval_id})? [y/N]: "
        ).strip().lower()
        approved = answer in {"y", "yes", "allow", "allow_once"}
        events.append(
            {
                "approval_id": approval_id,
                "tool": tool_name,
                "decision": "allow_once" if approved else "deny",
            }
        )
        return approved

    return decide


def _safe_runtime_posture(runtime: APIRuntime, agent_id: str | None) -> dict[str, Any]:
    """Read safe diagnostic posture from APIRuntime when supported."""
    posture_fn = getattr(runtime, "runtime_posture", None)
    inventory_fn = getattr(runtime, "tool_inventory_report", None)
    summary: dict[str, Any] = {}
    if callable(posture_fn):
        try:
            posture = posture_fn(agent_id=agent_id)
            summary["posture_keys"] = sorted(posture.keys())
            if "provider" in posture:
                summary["provider"] = posture.get("provider")
            if "permission_mode" in posture:
                summary["permission_mode"] = posture.get("permission_mode")
        except Exception as exc:  # pragma: no cover - defensive diagnostics capture
            summary["posture_error"] = str(exc)
    if callable(inventory_fn):
        try:
            inventory = inventory_fn(readiness=True)
            summary["builtin_tool_count"] = len(inventory)
        except Exception as exc:  # pragma: no cover
            summary["inventory_error"] = str(exc)
    return summary


def run_audit(
    options: AuditOptions,
    *,
    runtime: APIRuntime | None = None,
    prompt_fn: Callable[[str], str] | None = None,
    progress_callback: Callable[[object], None] | None = None,
) -> AuditRunBundle:
    """Execute the full OpenMinion 0.1 Sentinel workflow against options.repo_path."""
    repo_root = resolve_repo_root(options.repo_path)
    state_dir = options.state_dir or (Path.cwd() / ".minion_sentinel_state")
    state_dir.mkdir(parents=True, exist_ok=True)
    memory_path = default_memory_path(state_dir)

    prior_findings = load_prior_repo_findings(memory_path, repo_root.name)
    skill_text = load_skill_procedure(options.skill_path, repo_root)

    owns_runtime = runtime is None
    active_runtime = runtime or APIRuntime.from_config_path(
        options.config_path,
        logging_mode="interactive",
    )

    approval_events: list[dict[str, str]] = []
    chunk_counts: dict[str, int] = {}
    tool_calls: list[dict[str, object]] = []
    telemetry_dict: dict[str, int] = {}
    errors_list: list[dict[str, object]] = []
    streamed_summary: str | None = None
    stream_trace_id: str | None = None
    write_turn_text: str | None = None
    verification: SubagentVerification | None = None

    try:
        # Wrap JSON in a ```json fence so OpenMinion 0.1.26 bridge._decode_bridge_json_like()
        # does not double-parse ClosureJudgment.final_answer from str into dict.
        coordinator_instructions = (
            "You are Minion Sentinel, a Cortensor Hackathon #5 release auditor. "
            "Use run_full_audit_scan once, then reply with a ```json fenced block "
            "containing: repo_name, verdict (PASS|NEEDS_CHANGES|BLOCK), summary, "
            "findings (list of {category (security|sdk_compliance|reproducibility|tests|docs), "
            "severity (critical|high|medium|low|info), file_path, summary, recommendation}), "
            "checks_passed (list of strings), checks_failed (list of strings), "
            "recommended_next_steps (list of strings)."
        )

        prior_context = ""
        if prior_findings:
            latest = prior_findings[-1]
            prior_context = (
                f" Prior audit on {latest.get('recorded_at', 'earlier')} returned verdict "
                f"{latest.get('verdict', 'unknown')}; re-verify all findings."
            )

        skill_note = ""
        if skill_text:
            skill_note = " Follow the cortensor-audit checks (tree, diff, secrets, OpenMinion public API imports, pytest)."

        coordinator_instructions += prior_context

        repo_prompt_path = repo_root.as_posix()
        audit_prompt = (
            f"Audit repository {repo_prompt_path} against base_ref {options.base_ref} "
            f"using run_full_audit_scan.{skill_note} "
            "Format the final answer strictly as a ```json fenced block matching the AuditReport fields."
        )

        with Agent[str, AuditReport](
            name="sentinel-coordinator",
            instructions=coordinator_instructions,
            output_type=AuditReport,
            runtime=active_runtime,
            agent_id=options.agent_id,
            model=options.model,
            tools=READ_ONLY_AUDIT_TOOLS,
            session_id=options.session_id,
        ) as coordinator:
            if progress_callback is not None:
                coord_result = coordinator.run_stream(
                    audit_prompt,
                    session_id=options.session_id,
                    thread_id=options.thread_id,
                    resume=options.resume,
                    timeout_seconds=options.timeout_seconds,
                    on_delta=progress_callback,
                )
            else:
                coord_result = coordinator.run(
                    audit_prompt,
                    session_id=options.session_id,
                    thread_id=options.thread_id,
                    resume=options.resume,
                    timeout_seconds=options.timeout_seconds,
                )

            report: AuditReport = coord_result.output

            if options.verify_with_subagent:
                verifier = subagent(
                    coordinator,
                    name="verifier",
                    instructions=(
                        "Verify the audit findings using run_full_audit_scan and reply with a "
                        "```json fenced block containing: verified (bool), checked_claims "
                        "(list of strings), gaps (list of strings), notes (string)."
                    ),
                    model=options.model,
                    tools=READ_ONLY_AUDIT_TOOLS,
                    output_type=str,
                    timeout_seconds=int(options.timeout_seconds),
                )
                verify_prompt = (
                    f"Verify these audit findings for repository {repo_prompt_path} and "
                    "format the final answer strictly as a ```json fenced block with keys "
                    "verified, checked_claims, gaps, notes:\n"
                    f"{report.model_dump_json(indent=2)}"
                )
                verify_result = verifier.run(verify_prompt)
                verification = _coerce_subagent_verification(verify_result.text)

        # Exercise APIRuntime.submit_turn() streaming + TurnTelemetry + structured TurnError inspection
        if options.stream_executive_summary and hasattr(active_runtime, "submit_turn"):
            handle = active_runtime.submit_turn(
                payload={
                    "message": (
                        f"Summarize in 2 concise bullet points the release audit verdict "
                        f"({report.verdict}) for {report.repo_name}: {report.summary}"
                    ),
                    "session_id": options.session_id,
                    "deliver": False,
                    "inbound_metadata": {"caller_handles_delivery": "true"},
                    "timeout_seconds": options.timeout_seconds,
                    **({"agent_id": options.agent_id} if options.agent_id else {}),
                    **({"override_model": options.model} if options.model else {}),
                }
            )
            stream_trace_id = getattr(handle, "trace_id", None) or None
            for chunk in handle.stream(timeout_s=options.timeout_seconds):
                if isinstance(chunk, TurnChunk):
                    chunk_counts[chunk.kind] = chunk_counts.get(chunk.kind, 0) + 1
                    if chunk.kind == "approval" and chunk.data.get("phase") == "requested":
                        handle.resolve_approval(
                            approval_id=str(chunk.data["approval_id"]),
                            decision="deny",
                        )
            response: TurnResponse = handle.result(timeout_s=options.timeout_seconds)
            streamed_summary = response.final_text
            tool_calls = [
                {
                    "name": tc.name,
                    "count": tc.count,
                    "status": tc.status,
                    "duration_ms": tc.duration_ms,
                }
                for tc in response.tool_calls_summary
            ]
            telemetry_dict = {
                "tokens_in": response.telemetry.tokens_in,
                "tokens_out": response.telemetry.tokens_out,
                "duration_ms": response.telemetry.duration_ms,
                "retries": response.telemetry.retries,
                "queue_wait_ms": response.telemetry.queue_wait_ms,
            }
            errors_list = [
                {
                    "code": err.code,
                    "message": err.message,
                    "retryable": err.retryable,
                }
                for err in response.errors
            ]

        diagnostics = DiagnosticsRecord(
            session_id=coord_result.session_id or options.session_id,
            trace_id=(
                str(
                    coord_result.metadata.get("trace_id")
                    or coord_result.metadata.get("request_id")
                    or stream_trace_id
                    or ""
                )
                or None
            ),
            run_id=coord_result.run_id,
            thread_id=coord_result.thread_id,
            resumed_from_thread_id=options.thread_id if options.resume or options.thread_id else None,
            model_provider=(coord_result.metadata.get("provider") if isinstance(coord_result.metadata, dict) else None),
            approval_events=[],
            stream_chunk_counts=chunk_counts,
            tool_calls=tool_calls,
            telemetry=telemetry_dict or {
                k: int(v)
                for k, v in coord_result.stats.items()
                if isinstance(v, (int, float))
            },
            errors=errors_list,
            runtime_posture_summary=_safe_runtime_posture(active_runtime, options.agent_id),
            subagent_verification=verification,
        )

        markdown_report = render_markdown_report(report, diagnostics)

        if options.write_report:
            callback = _make_approval_callback(
                options.approval_mode,
                events=approval_events,
                prompt_fn=prompt_fn,
            )
            writer_tool = make_write_audit_tool(markdown_report)
            with Agent[str, str](
                name="sentinel-writer",
                instructions=(
                    "Call write_audit_report once with the requested repo_path and filename, "
                    "then confirm the path written."
                ),
                runtime=active_runtime,
                agent_id=options.agent_id,
                model=options.model,
                tools=[writer_tool],
                forced_tools=["write_audit_report"],
                session_id=f"{options.session_id}-write",
            ) as writer:
                write_result = writer.run(
                    f"Write RELEASE_AUDIT.md inside {repo_prompt_path}.",
                    session_id=f"{options.session_id}-write",
                    timeout_seconds=options.timeout_seconds,
                    approval_callback=callback,
                )
                write_turn_text = write_result.text
                if write_result.metadata.get("respond_kind") == "policy_confirmation_prompt":
                    approval_events.append(
                        {
                            "approval_id": str(write_result.metadata.get("approval_id", "pending")),
                            "tool": "write_audit_report",
                            "decision": "paused_for_operator",
                        }
                    )

        diagnostics = diagnostics.model_copy(update={"approval_events": list(approval_events)})
        record_audit_memory(memory_path, report, session_id=diagnostics.session_id)

        diagnostics_path = state_dir / f"diagnostics_{diagnostics.session_id}.json"
        diagnostics_path.write_text(
            diagnostics.model_dump_json(indent=2),
            encoding="utf-8",
        )

        return AuditRunBundle(
            report=report,
            diagnostics=diagnostics,
            markdown_report=markdown_report,
            write_turn_text=write_turn_text,
            streamed_summary=streamed_summary,
            diagnostics_path=diagnostics_path,
        )
    except (ProviderError, TurnTimeoutError, AgentOutputValidationError):
        raise
    finally:
        if owns_runtime:
            active_runtime.close()

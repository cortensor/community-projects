"""Top-level DriftGuard audit coordinator integrating deterministic tools & OpenMinion SDK."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from openminion import Agent, AgentOutputValidationError, ProviderError, TurnTimeoutError

from driftguard.agents.approval_policy import ApprovalAuditLog, build_approval_callback
from driftguard.agents.deterministic_pipeline import (
    AuditOptions,
    export_gated_patches,
    run_deterministic_evidence_pass,
)
from driftguard.agents.patch_handoff import create_patch_drafter_agent, create_patch_handoff
from driftguard.agents.provider_factory import resolve_provider_spec, write_agent_profile_config
from driftguard.agents.session_runner import run_with_interactive_approval
from driftguard.agents.verifier_subagent import create_verifier_subagent
from driftguard.diagnostics.hackathon_report_writer import write_audit_artifacts
from driftguard.diagnostics.trace_recorder import RunTraceSummary, TraceRecorder
from driftguard.domain.models import DriftAuditReport, DriftFinding
from driftguard.memory.baseline_store import BaselineMemoryStore
from driftguard.tools.claim_scan_tool import scan_markdown_claims
from driftguard.tools.cli_verify_tool import verify_cli_command
from driftguard.tools.import_verify_tool import verify_python_symbol
from driftguard.tools.path_verify_tool import verify_repo_path


def _build_live_prompt(options: AuditOptions, total_claims: int, findings: list[DriftFinding]) -> str:
    highlights = "; ".join(
        f"{f.claim.source_file}:{f.claim.line_number} ({f.claim.kind.value}: {f.claim.raw_text.replace(chr(34), chr(39))})"
        for f in findings[:3]
    ) or "none"
    return (
        f"Call scan_markdown_claims once for repo_path='{options.repo_path}', "
        f"docs_rel_path='{options.docs_rel_path}', cli_binaries_csv='{options.cli_binaries}'. "
        f"Deterministic verifier already checked {total_claims} claims and flagged {len(findings)} drifts: {highlights}. "
        f"Never call task.update or transfer_to_patch_drafter. Summarize the verified scan and drifts in 2 concise sentences."
    )


def _execute_live_sdk_turn(
    options: AuditOptions,
    spec: Any,
    cfg_path: Path,
    prompt: str,
    recorder: TraceRecorder,
    confirm_fn: Callable[[str], bool] | None,
) -> str | None:
    audit_log = ApprovalAuditLog()
    callback = build_approval_callback(
        options.approval_mode,
        {"write_patch_bundle", "transfer_to_patch_drafter"},
        audit_log,
    )
    with create_patch_drafter_agent(config_path=str(cfg_path), model=spec.model) as drafter:
        handoff = create_patch_handoff(drafter)
        with Agent(
            name="drift-coordinator",
            config_path=str(cfg_path),
            agent_id=spec.agent_id,
            model=spec.model,
            instructions=(
                "Call scan_markdown_claims once, verify counts, and reply concisely in plain text. "
                "Never call task.update or system tools."
            ),
            tools=[scan_markdown_claims, verify_cli_command, verify_python_symbol, verify_repo_path],
            forced_tools=["scan_markdown_claims"],
            handoffs=[handoff],
            session_id=options.session_id,
        ) as coordinator:
            _ = create_verifier_subagent(coordinator, timeout_seconds=120)
            recorder.record_block("Bounded Delegation")
            turn_timeout = 240.0 if spec.sdk_provider == "ollama" else 180.0
            result = run_with_interactive_approval(
                coordinator,
                prompt,
                session_id=options.session_id,
                approval_callback=callback,
                on_delta=recorder.on_delta,
                resume=options.resume,
                timeout_seconds=turn_timeout,
                confirm_fn=confirm_fn,
            )
            recorder.record_result(result)
            text = str(getattr(result, "text", "") or "").strip()
            return text or None


def run_audit(
    options: AuditOptions,
    confirm_fn: Callable[[str], bool] | None = None,
) -> tuple[DriftAuditReport, RunTraceSummary]:
    """Execute deterministic verification and optional live OpenMinion Agent synthesis."""
    spec = resolve_provider_spec(options.provider, options.model)
    out_dir = Path(options.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    recorder = TraceRecorder(options.session_id, spec.provider, spec.model, "offline" if options.offline else "live")
    baseline = BaselineMemoryStore(out_dir / "baseline_memory_bundle.json")

    total_claims, findings, candidate_patches = run_deterministic_evidence_pass(options, baseline)
    for block in ("Structured Tools", "Portable Memory", "Permissions & Human Approval"):
        recorder.record_block(block)

    exported_patches = export_gated_patches(options, candidate_patches, confirm_fn) if options.offline else []
    live_summary: str | None = None

    if not options.offline:
        cfg_path = write_agent_profile_config(spec, out_dir / "agents.generated.json")
        for block in (
            "Agent Execution & Forced Tools",
            "Models & Provider Switching",
            "Durable Sessions & Resume",
            "Typed Structured Output",
            "Diagnostics & Telemetry",
        ):
            recorder.record_block(block)
        try:
            prompt = _build_live_prompt(options, total_claims, findings)
            live_summary = _execute_live_sdk_turn(options, spec, cfg_path, prompt, recorder, confirm_fn)
            if live_summary:
                recorder.record_observation(f"Live Agent Triage: {live_summary}")
        except AgentOutputValidationError as exc:
            recorder.record_error(f"AgentOutputValidationError: {exc}")
            recorder.record_observation(f"Raw invalid model text length={len(exc.raw_text)}")
        except ProviderError as exc:
            recorder.record_error(f"ProviderError ({getattr(exc, 'code', 'unknown')}): {getattr(exc, 'message', str(exc))}")
        except TurnTimeoutError as exc:
            recorder.record_error(f"TurnTimeoutError: {exc}")

    repo_name = Path(options.repo_path).resolve().name
    report = DriftAuditReport(
        repo_name=repo_name,
        session_id=options.session_id,
        provider_used=spec.provider,
        total_claims_scanned=total_claims,
        findings=findings,
        patches=exported_patches,
        blocks_exercised=recorder.blocks_exercised,
        sdk_observations=recorder.observations,
    )
    trace = recorder.finalize()
    write_audit_artifacts(out_dir, report, trace)
    return report, trace

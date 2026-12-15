"""OpenMinion 0.1.26 agent orchestration for Proof-of-Inference & config readiness audits."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
from pathlib import Path
from typing import Any, Callable

from openminion import (
    Agent,
    AgentOutputValidationError,
    APIRuntime,
    ProviderError,
    TurnTimeoutError,
    subagent,
)

from cortensor_poi_sentinel.models import ConsensusMetrics, CriticReview, PoIAuditVerdict
from cortensor_poi_sentinel.runtime_factory import (
    build_isolated_runtime,
    export_audit_memory_bundle,
)
from cortensor_poi_sentinel.scanner import compute_consensus, probe_endpoint
from cortensor_poi_sentinel.tools import EvidenceLedger, build_sentinel_tools


@dataclass
class AuditRunReport:
    """Complete audit execution summary including primary verdict and critic check."""

    verdict: PoIAuditVerdict
    critic: CriticReview
    consensus: ConsensusMetrics | None
    session_id: str
    thread_id: str | None
    critic_thread_id: str | None
    run_id: str | None
    report_path: str | None
    bundle_path: str | None
    ledger: EvidenceLedger


@dataclass
class StreamedTurnSummary:
    """Summary of an APIRuntime.submit_turn() streamed execution."""

    trace_id: str
    schema_versions: list[str] = field(default_factory=list)
    chunk_kinds: list[str] = field(default_factory=list)
    sequences: list[int] = field(default_factory=list)
    approval_outcomes: list[dict[str, Any]] = field(default_factory=list)
    final_text: str = ""
    errors: list[dict[str, Any]] = field(default_factory=list)


def default_approval_callback(allow_write: bool) -> Callable[[str, dict[str, Any], str], bool]:
    """Return an explicit operator policy callback for WRITE_SAFE tool confirmations."""

    def _decide(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        del args, approval_id
        if tool_name == "write_audit_report":
            return allow_write
        return False

    return _decide


def run_poi_audit(
    *,
    workspace_dir: Path,
    state_dir: Path,
    report_dir: Path | None = None,
    runtime: APIRuntime | None = None,
    provider: str = "cortensor",
    model: str | None = None,
    base_url: str | None = None,
    api_mode: str = "openai_chat",
    endpoints: list[str] | None = None,
    probe_prompt: str = 'Return JSON {"status":"ok","network":"cortensor-mainnet-alpha"}',
    expected_keys: list[str] | None = None,
    session_id: str = "poi-sentinel-session",
    timeout_seconds: int = 30,
    write_report: bool = False,
    allow_write_approval: bool = False,
    bundle_path: Path | None = None,
    api_key: str = "",
) -> AuditRunReport:
    """Run primary PoI + hygiene audit Agent, bounded Critic subagent, and optional write."""
    resolved_workspace = workspace_dir.resolve()
    resolved_report_dir = (report_dir or (state_dir / "reports")).resolve()
    ledger = EvidenceLedger()

    if endpoints:
        samples = [
            probe_endpoint(
                endpoint=ep,
                prompt=probe_prompt,
                model=model or "gpt-oss-20b",
                session_id=idx,
                api_key=api_key,
                expected_keys=expected_keys,
            )
            for idx, ep in enumerate(endpoints, start=1)
        ]
        ledger.samples = samples
        ledger.consensus = compute_consensus(samples)

    tools_map = build_sentinel_tools(
        workspace_dir=resolved_workspace,
        report_dir=resolved_report_dir,
        ledger=ledger,
        api_key=api_key,
    )

    owns_runtime = runtime is None
    active_runtime = runtime or build_isolated_runtime(
        state_dir=state_dir,
        provider=provider,
        model=model,
        base_url=base_url,
        api_mode=api_mode,
        timeout_seconds=timeout_seconds,
    )

    try:
        consensus_snapshot = (
            ledger.consensus.model_dump() if ledger.consensus is not None else None
        )
        primary_prompt = (
            'Call inspect_workspace_config(target_subdir="") to inspect the workspace, combine with the '
            f"recorded PoI consensus snapshot ({json.dumps(consensus_snapshot)}), and return "
            "a strict JSON PoIAuditVerdict."
        )

        with Agent(
            name="poi-sentinel",
            runtime=active_runtime,
            instructions=(
                'You are Cortensor PoI Sentinel. Always call inspect_workspace_config with target_subdir="" first, '
                "then output ONLY a valid JSON object (no prose) matching PoIAuditVerdict with exact keys: "
                '"verdict" ("PASS"|"WARN"|"FAIL"), '
                '"consensus_score" (float 0.0..1.0; use 1.0 if consensus snapshot is null), '
                '"agreement_ratio" (float 0.0..1.0; use 1.0 if consensus snapshot is null), '
                '"hygiene_issue_count" (int matching observed hygiene_issue_count from inspect_workspace_config), '
                '"verified_claims" (list[str]), "findings" (list[str]), "summary" (str), '
                '"recommended_actions" (list[str]). Ground every number strictly in observed tool output.'
            ),
            tools=[tools_map["inspect_workspace_config"], tools_map["probe_poi_consensus"]],
            forced_tools=["inspect_workspace_config"],
            output_type=PoIAuditVerdict,
            session_id=session_id,
        ) as primary_agent:
            primary_result = primary_agent.run(
                primary_prompt,
                timeout_seconds=float(timeout_seconds),
            )
            verdict: PoIAuditVerdict = primary_result.output

            critic = subagent(
                primary_agent,
                name="poi-critic",
                instructions=(
                    "Call verify_evidence_claims passing the exact JSON object string from "
                    "CLAIMED_METRICS= as claimed_metrics_json, then return ONLY a strict JSON "
                    'object matching CriticReview with exact keys: "grounded" (bool), '
                    '"unverified_claims" (list[str]), "notes" (str).'
                ),
                tools=[tools_map["verify_evidence_claims"]],
                output_type=CriticReview,
                timeout_seconds=int(timeout_seconds),
            )
            critic.forced_tools = ["verify_evidence_claims"]
            claimed_json = json.dumps(
                {
                    "hygiene_issue_count": verdict.hygiene_issue_count,
                    "agreement_ratio": verdict.agreement_ratio,
                }
            )
            critic_result = critic.run(
                "Call verify_evidence_claims with claimed_metrics_json equal to the CLAIMED_METRICS JSON "
                "below, and reply ONLY with a strict JSON object containing keys "
                '"grounded" (bool), "unverified_claims" (list[str]), and "notes" (str).\n'
                f"CLAIMED_METRICS={claimed_json}"
            )
            critic_review: CriticReview = critic_result.output

        report_path: str | None = None
        if write_report:
            with Agent(
                name="poi-reporter",
                runtime=active_runtime,
                instructions=(
                    'Call write_audit_report with filename="poi-audit-report.md" and content '
                    "containing a concise Markdown PoI audit report."
                ),
                tools=[tools_map["write_audit_report"]],
                forced_tools=["write_audit_report"],
                session_id=session_id,
            ) as reporter:
                reporter.run(
                    (
                        'Write "poi-audit-report.md" via write_audit_report summarizing: '
                        f"verdict={verdict.verdict}, hygiene_issue_count={verdict.hygiene_issue_count}, "
                        f"agreement_ratio={verdict.agreement_ratio}, critic_grounded={critic_review.grounded}."
                    ),
                    timeout_seconds=float(timeout_seconds),
                    approval_callback=default_approval_callback(allow_write_approval),
                )
            if ledger.reports_written:
                report_path = ledger.reports_written[-1]

        written_bundle_path: str | None = None
        if bundle_path is not None:
            export_audit_memory_bundle(
                verdict=verdict,
                session_id=session_id,
                workspace=str(resolved_workspace),
                bundle_path=bundle_path,
            )
            written_bundle_path = str(bundle_path.resolve())

        return AuditRunReport(
            verdict=verdict,
            critic=critic_review,
            consensus=ledger.consensus,
            session_id=primary_result.session_id or session_id,
            thread_id=primary_result.thread_id,
            critic_thread_id=critic_result.thread_id,
            run_id=primary_result.run_id,
            report_path=report_path,
            bundle_path=written_bundle_path,
            ledger=ledger,
        )
    except (ProviderError, TurnTimeoutError, AgentOutputValidationError):
        raise
    finally:
        if owns_runtime:
            active_runtime.close()


def run_streamed_audit(
    *,
    runtime: APIRuntime,
    message: str,
    session_id: str,
    idempotency_key: str,
    approval_decision: str = "deny",
    timeout_seconds: float = 30.0,
    allowed_tools: list[str] | None = None,
    forced_tools: list[str] | None = None,
) -> StreamedTurnSummary:
    """Submit a turn via APIRuntime.submit_turn() and stream openminion.turn-stream.v1 chunks."""
    payload: dict[str, Any] = {
        "message": message,
        "session_id": session_id,
        "agent_id": "default",
        "idempotency_key": idempotency_key,
        "timeout_seconds": timeout_seconds,
        "deliver": False,
    }
    if allowed_tools is not None:
        payload["allowed_tools"] = list(allowed_tools)
    if forced_tools is not None:
        payload["forced_tools"] = list(forced_tools)

    handle = runtime.submit_turn(payload=payload)
    summary = StreamedTurnSummary(trace_id=handle.trace_id)
    for chunk in handle.stream():
        summary.schema_versions.append(chunk.schema_version)
        summary.chunk_kinds.append(chunk.kind)
        summary.sequences.append(chunk.sequence)
        if chunk.kind == "approval":
            summary.approval_outcomes.append(dict(chunk.data))
            if chunk.data.get("phase") == "requested" and "approval_id" in chunk.data:
                handle.resolve_approval(
                    approval_id=str(chunk.data["approval_id"]),
                    decision=approval_decision,
                )
    response = handle.result(timeout_s=timeout_seconds)
    summary.final_text = response.final_text
    summary.errors = [
        {"code": err.code, "message": err.message, "retryable": err.retryable}
        for err in response.errors
    ]
    return summary

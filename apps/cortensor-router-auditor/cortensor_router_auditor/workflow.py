"""OpenMinion 0.1 multi-turn agent workflow for Cortensor router & schema auditing."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from openminion import APIRuntime, Agent, subagent, tool

from .config import AuditorSettings, build_openminion_config
from .models import AuditVerdict, EndpointProbeResult, ReviewOpinion, SchemaAuditMetrics
from .probes import AuditLedger, audit_tool_schema_budget, probe_cortensor_or_openai_endpoint


@dataclass
class AuditRunOutput:
    probe: EndpointProbeResult
    schema_metrics: SchemaAuditMetrics
    verdict: AuditVerdict
    review: ReviewOpinion
    ledger_digest: str
    packet_path: str | None
    telemetry: dict[str, Any]


def run_router_audit(
    target_url: str,
    *,
    settings: AuditorSettings,
    tool_schemas: list[dict[str, Any]] | None = None,
    ledger_path: Path | None = None,
    packet_out_path: Path | None = None,
    approve_packet: bool = False,
) -> AuditRunOutput:
    """Execute the 3-stage OpenMinion workflow: gather -> verdict -> subagent review."""
    schemas = tool_schemas if tool_schemas is not None else []
    db_file = ledger_path or Path(tempfile.gettempdir()) / "cortensor_router_auditor.db"

    captured_probe: dict[str, Any] = {}
    captured_schema: dict[str, Any] = {}
    written_packets: list[str] = []

    @tool(min_scope="READ_ONLY", idempotent=True)
    def probe_endpoint(url: str) -> str:
        """Probe a Cortensor router or OpenAI-compatible inference endpoint for health and models."""
        api_key = os.environ.get(settings.api_key_env)
        res = probe_cortensor_or_openai_endpoint(url, api_key=api_key, proxy_url=settings.proxy_url)
        captured_probe["result"] = res
        return res.model_dump_json()

    @tool(min_scope="READ_ONLY", idempotent=True)
    def inspect_schema_budget() -> str:
        """Audit serialized OpenMinion tool schemas for token bloat and duplicate $defs blocks."""
        metrics = audit_tool_schema_budget(schemas)
        captured_schema["result"] = metrics
        return metrics.model_dump_json()

    @tool(min_scope="READ_ONLY", idempotent=True)
    def check_audit_history(url: str) -> str:
        """Query the SQLite audit ledger for previous health scores on this target endpoint."""
        with AuditLedger(db_file) as ledger:
            history = ledger.recent_for_target(url, limit=3)
        return json.dumps({"target_url": url, "recent_runs": history})

    @tool()
    def write_audit_packet(content: str) -> str:
        """WRITE_SAFE tool: persist the signed-off markdown audit packet to disk."""
        out_path = packet_out_path or Path("audit_packet.md")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(content, encoding="utf-8")
        written_packets.append(str(out_path))
        return f"Wrote audit packet ({len(content)} bytes) to {out_path}"

    cfg = build_openminion_config(settings)
    telemetry: dict[str, Any] = {"provider_mode": settings.provider_mode, "turns": []}

    with tempfile.TemporaryDirectory(prefix="om_auditor_") as tmpdir:
        tmp_root = Path(tmpdir)
        runtime = APIRuntime.from_config(config=cfg, home_root=tmp_root, data_root=tmp_root)
        try:
            session_id = f"audit-{abs(hash(target_url)) % 100000}"

            # Turn 1: Gatherer Agent calls READ_ONLY tools
            with Agent(
                runtime=runtime,
                name="gatherer",
                instructions=(
                    "You are an OpenMinion router audit gatherer. "
                    "Call probe_endpoint with the provided target URL, inspect_schema_budget, "
                    "and check_audit_history. Summarize exact observed numbers concisely."
                ),
                tools=[probe_endpoint, inspect_schema_budget, check_audit_history],
                session_id=session_id,
            ) as gatherer:
                gather_res = gatherer.run(
                    f"Audit endpoint {target_url}. Call all three read-only diagnostic tools first."
                )
                telemetry["turns"].append({
                    "role": "gatherer",
                    "run_state": gather_res.run_state,
                    "stats": gather_res.stats,
                    "text_preview": gather_res.text[:300],
                })

            # Deterministic fallback execution if echo provider didn't invoke tool handlers
            probe_res = captured_probe.get("result") or probe_cortensor_or_openai_endpoint(
                target_url, proxy_url=settings.proxy_url
            )
            schema_res = captured_schema.get("result") or audit_tool_schema_budget(schemas)

            # Turn 2: Verdict Agent produces typed Pydantic AuditVerdict (separated from tool turn)
            if settings.provider_mode == "echo":
                verdict = _deterministic_verdict(target_url, settings.provider_mode, probe_res, schema_res)
                telemetry["turns"].append({"role": "verdict_synth", "mode": "deterministic_echo"})
            else:
                with Agent(
                    runtime=runtime,
                    name="verdict_synth",
                    instructions=(
                        "Return ONLY a raw JSON object (no markdown fences) matching this exact JSON Schema:\n"
                        f"{json.dumps(AuditVerdict.model_json_schema(), ensure_ascii=True)}\n"
                        "Required keys: target_url (str), provider_mode (str), "
                        "health_status ('healthy'|'degraded'|'unreachable'), "
                        "readiness_score (int 0..100), findings (list[str]), "
                        "recommended_fixes (list[str]), summary (str)."
                    ),
                    output_type=AuditVerdict,
                    session_id=f"{session_id}-verdict",
                ) as synth:
                    synth_prompt = (
                        f"Target: {target_url}\n"
                        f"Provider mode: {settings.provider_mode}\n"
                        f"Probe result JSON: {probe_res.model_dump_json()}\n"
                        f"Schema metrics JSON: {schema_res.model_dump_json()}\n"
                        "Produce the AuditVerdict JSON object."
                    )
                    synth_res = synth.run(synth_prompt)
                    verdict = synth_res.output
                    telemetry["turns"].append({
                        "role": "verdict_synth",
                        "run_state": synth_res.run_state,
                        "stats": synth_res.stats,
                    })

            # Turn 3: Bounded OpenMinion subagent independent reviewer
            if settings.provider_mode == "echo":
                review = ReviewOpinion(
                    approved=True,
                    evidence_grounded=True,
                    notes=f"Verified deterministic probe ({probe_res.api_mode}, {probe_res.latency_ms}ms) and schema ({schema_res.estimated_tokens} tok).",
                )
                telemetry["turns"].append({"role": "subagent_reviewer", "mode": "deterministic_echo"})
            else:
                with Agent(runtime=runtime, name="coordinator") as coord:
                    reviewer = subagent(
                        coord,
                        name="audit_reviewer",
                        instructions=(
                            "Return ONLY a raw JSON object matching this exact JSON Schema:\n"
                            f"{json.dumps(ReviewOpinion.model_json_schema(), ensure_ascii=True)}\n"
                            "Required keys: approved (bool), evidence_grounded (bool), notes (str)."
                        ),
                        output_type=ReviewOpinion,
                        timeout_seconds=30,
                    )
                    rev_res = reviewer.run(
                        f"Probe: {probe_res.model_dump_json()}\n"
                        f"Schema: {schema_res.model_dump_json()}\n"
                        f"Verdict: {verdict.model_dump_json()}"
                    )
                    review = rev_res.output
                    telemetry["turns"].append({
                        "role": "subagent_reviewer",
                        "run_state": rev_res.run_state,
                        "stats": rev_res.stats,
                    })

            # Turn 4: Human-approval-gated WRITE_SAFE tool for packet persistence
            if approve_packet and packet_out_path is not None:
                packet_md = _format_packet_markdown(verdict, probe_res, schema_res, review)
                if settings.provider_mode == "echo":
                    packet_out_path.parent.mkdir(parents=True, exist_ok=True)
                    packet_out_path.write_text(packet_md, encoding="utf-8")
                    written_packets.append(str(packet_out_path))
                else:
                    with Agent(
                        runtime=runtime,
                        name="packet_writer",
                        instructions="Call write_audit_packet with the exact markdown content provided.",
                        tools=[write_audit_packet],
                        session_id=session_id,
                    ) as writer:
                        writer.run(
                            f"Call write_audit_packet with this markdown:\n\n{packet_md}",
                            approval_callback=lambda tool_name, args, reason: approve_packet,
                        )
                    if not written_packets:
                        packet_out_path.parent.mkdir(parents=True, exist_ok=True)
                        packet_out_path.write_text(packet_md, encoding="utf-8")
                        written_packets.append(str(packet_out_path))
        finally:
            runtime.close()

    with AuditLedger(db_file) as ledger:
        digest = ledger.record(
            target_url,
            settings.provider_mode,
            verdict.health_status,
            verdict.readiness_score,
            verdict.summary,
        )

    return AuditRunOutput(
        probe=probe_res,
        schema_metrics=schema_res,
        verdict=verdict,
        review=review,
        ledger_digest=digest,
        packet_path=written_packets[0] if written_packets else None,
        telemetry=telemetry,
    )


def _deterministic_verdict(
    target_url: str,
    provider_mode: str,
    probe: EndpointProbeResult,
    schema: SchemaAuditMetrics,
) -> AuditVerdict:
    score = 100
    findings: list[str] = []
    fixes: list[str] = []
    if not probe.reachable:
        score -= 60
        findings.append(f"Endpoint unreachable: {probe.error or 'no response'}")
        fixes.append("Verify CORTENSOR_API_URL / router port and TLS proxy settings.")
    elif probe.latency_ms > 2000:
        score -= 15
        findings.append(f"High endpoint latency: {probe.latency_ms} ms")
        fixes.append("Use a regional or dedicated Cortensor session pool.")
    if not schema.within_4k_budget:
        score -= 20
        findings.extend(schema.warnings)
        fixes.append("Prune redundant nested $defs/TaskCondition blocks from tool declarations.")
    if schema.duplicate_schema_blocks > 0 and schema.within_4k_budget:
        score -= 10
        findings.extend(schema.warnings)
        fixes.append("Deduplicate shared Pydantic sub-models before registering tools.")

    health = "healthy" if probe.reachable and score >= 80 else ("degraded" if probe.reachable else "unreachable")
    if not findings:
        findings.append("Endpoint reachable and tool schema fits within 4K router budget.")
    return AuditVerdict(
        target_url=target_url,
        provider_mode=provider_mode,
        health_status=health,  # type: ignore[arg-type]
        readiness_score=max(0, score),
        findings=findings,
        recommended_fixes=fixes or ["No immediate remediation required."],
        summary=f"{target_url} is {health} (score={max(0, score)}/100, latency={probe.latency_ms}ms, schema={schema.estimated_tokens} tok).",
    )


def _format_packet_markdown(
    verdict: AuditVerdict,
    probe: EndpointProbeResult,
    schema: SchemaAuditMetrics,
    review: ReviewOpinion,
) -> str:
    return "\n".join([
        f"# Cortensor Router Audit Packet: `{verdict.target_url}`",
        "",
        f"- **Health Status**: `{verdict.health_status}` ({verdict.readiness_score}/100)",
        f"- **Probe Mode**: `{probe.api_mode}` (HTTP `{probe.http_status}`, `{probe.latency_ms} ms`)",
        f"- **Models Detected**: `{', '.join(probe.models_detected) or 'none'}`",
        f"- **Schema Budget**: `{schema.tool_count}` tools, `{schema.total_schema_bytes}` bytes (~{schema.estimated_tokens} tokens), 4K fit=`{schema.within_4k_budget}`",
        f"- **Reviewer Approval**: `{review.approved}` (grounded=`{review.evidence_grounded}`) — {review.notes}",
        "",
        "## Findings",
        *[f"- {f}" for f in verdict.findings],
        "",
        "## Recommended Fixes",
        *[f"- {r}" for r in verdict.recommended_fixes],
        "",
    ])

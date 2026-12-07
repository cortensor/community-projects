"""CorDoctor orchestration engine built natively on the OpenMinion 0.1.25 Python SDK."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import os
from pathlib import Path
import time
from typing import Any, Callable
from uuid import uuid4

import openminion
from openminion import (
    APIRuntime,
    Agent,
    AgentOutputValidationError,
    ProviderError,
    TurnTimeoutError,
    subagent,
)
from openminion.api import TurnChunk, TurnResponse
from openminion.cli.presentation.session_timeline import build_timeline, timeline_payload
from openminion.modules.session.approval import group_approval_events

from cordoctor.memory_store import IncidentRunbookStore
from cordoctor.models import (
    DiagnosticFinding,
    DoctorReport,
    SecurityAuditSummary,
    VerificationReport,
)
from cordoctor.tools import (
    READ_ONLY_DIAGNOSTIC_TOOLS,
    REMEDIATION_TOOLS,
    analyze_workspace_config,
    canonical_sha256_digest,
    inspect_workspace_bundle,
    probe_cortensor_poi_sla,
    probe_cortensor_poi_sla_sync,
    redact_secrets,
)

ApprovalMode = str  # "allow_once" | "deny" | "ask"


@dataclass
class TurnMetric:
    """Telemetry captured from one OpenMinion SDK turn."""

    stage: str
    run_id: str | None
    session_id: str | None
    thread_id: str | None
    duration_ms: int
    llm_calls: int
    tool_calls: int
    input_tokens: int
    output_tokens: int


@dataclass
class WorkflowOutcome:
    """Complete result of a CorDoctor diagnostic/remediation run."""

    workspace_dir: str
    session_id: str
    evidence_summary: str
    security_audit: SecurityAuditSummary
    report: DoctorReport
    approval_mode: str
    openminion_version: str = getattr(openminion, "__version__", "unknown")
    approval_events: list[dict[str, Any]] = field(default_factory=list)
    remediation_executed: bool = False
    remediation_reply: str = ""
    verification: VerificationReport | None = None
    saved_runbook_id: str | None = None
    metrics: list[TurnMetric] = field(default_factory=list)
    progress_events_count: int = 0
    poi_probe: dict[str, Any] | None = None
    session_timeline: dict[str, Any] = field(default_factory=dict)
    durable_approvals: list[dict[str, Any]] = field(default_factory=list)
    durable_audit_count: int = 0
    plugin_tools_loaded: list[str] = field(default_factory=list)
    config_before: str = ""
    config_after: str = ""
    receipt_sha256: str = ""


def _default_plugins_dir() -> Path | None:
    candidate = Path(__file__).resolve().parents[2] / "plugins"
    return candidate if (candidate / "cordoctor_plugin.manifest.json").is_file() else None


def build_doctor_runtime_config(
    runtime_dir: Path,
    *,
    provider_preset: str = "auto",
    enable_cordoctor_plugin: bool = False,
) -> tuple[Path, str]:
    """Build an isolated, secret-free OpenMinion config file for CorDoctor's own runtime.

    Credentials remain strictly in environment variables via ``api_key_env``.
    """
    runtime_dir.mkdir(parents=True, exist_ok=True)
    template_path = Path(__file__).resolve().parents[2] / "configs" / "agents.example.json"
    cfg = json.loads(template_path.read_text(encoding="utf-8"))

    # Select active provider from environment or explicit preset
    use_cortensor_router = provider_preset == "cortensor-router" or (
        provider_preset == "auto"
        and os.environ.get("CORTENSOR_API_MODE", "").lower() == "cortensor_completion"
    )
    use_cortensor_portal = provider_preset == "cortensor-portal" or (
        provider_preset == "auto"
        and bool(os.environ.get("CORTENSOR_API_KEY", "").strip())
        and not os.environ.get("OPENAI_COMPATIBLE_API_KEY", "").strip()
    )

    if use_cortensor_router:
        agent_id = "cordoctor-cortensor-router"
        if url := os.environ.get("CORTENSOR_API_URL", "").strip():
            cfg["providers"]["cortensor"]["base_url"] = url
        if model := os.environ.get("CORTENSOR_MODEL", "").strip():
            cfg["providers"]["cortensor"]["model"] = model
    elif use_cortensor_portal:
        agent_id = "cordoctor-cortensor-portal"
        portal_url = os.environ.get("CORTENSOR_API_URL", "https://api.cortensor.app/v1").strip()
        portal_model = os.environ.get("CORTENSOR_MODEL", "oss-20b").strip()
        conn = cfg["agents"]["cordoctor-cortensor-portal"]["model_connections"]["cortensor-portal"]
        conn["models"] = [portal_model]
        conn["provider_config_overrides"]["base_url"] = portal_url
    else:
        agent_id = "cordoctor"
        base_url = os.environ.get(
            "OPENAI_COMPATIBLE_BASE_URL", "https://api.openai.com/v1"
        ).strip()
        model = os.environ.get("OPENAI_COMPATIBLE_MODEL", "gpt-4.1-mini").strip()
        key_env = (
            "OPENAI_COMPATIBLE_API_KEY"
            if os.environ.get("OPENAI_COMPATIBLE_API_KEY", "").strip()
            else "OPENAI_API_KEY"
        )
        cfg["providers"]["openai"]["base_url"] = base_url
        cfg["providers"]["openai"]["model"] = model
        cfg["providers"]["openai"]["api_key_env"] = key_env
        cfg["providers"]["openai"]["api_key"] = ""

    cfg["default_agent"] = agent_id
    cfg["storage"]["path"] = "state/openminion.db"

    enabled_plugins = list(cfg.get("enabled_plugins") or ["validate"])
    if enable_cordoctor_plugin and "cordoctor" not in enabled_plugins:
        enabled_plugins.append("cordoctor")
    cfg["enabled_plugins"] = enabled_plugins

    out_path = runtime_dir / "cordoctor_agents.json"
    out_path.write_text(json.dumps(cfg, indent=2) + "\n", encoding="utf-8")
    return out_path, agent_id


def _record_metric(stage: str, result: Any, fallback_ms: int) -> TurnMetric:
    stats = getattr(result, "stats", {}) or {}
    return TurnMetric(
        stage=stage,
        run_id=getattr(result, "run_id", None),
        session_id=getattr(result, "session_id", None),
        thread_id=getattr(result, "thread_id", None),
        duration_ms=int(stats.get("duration_ms") or fallback_ms),
        llm_calls=int(stats.get("llm_calls") or 0),
        tool_calls=int(stats.get("tool_calls") or 0),
        input_tokens=int(stats.get("input_tokens") or 0),
        output_tokens=int(stats.get("output_tokens") or 0),
    )


def _read_redacted_agents_json(workspace_dir: str) -> str:
    ws = Path(workspace_dir)
    for candidate in (ws / "agents.json", ws / ".openminion" / "agents.json"):
        if candidate.is_file():
            return redact_secrets(candidate.read_text(encoding="utf-8", errors="replace"))
    return ""


class CorDoctorEngine:
    """Multi-stage diagnostic & approval-gated remediation workflow on OpenMinion 0.1.25."""

    def __init__(
        self,
        *,
        runtime_root: str | Path,
        memory_bundle_path: str | Path | None = None,
        provider_preset: str = "auto",
        turn_timeout_seconds: float = 120.0,
        enable_plugin: bool = True,
    ) -> None:
        self.runtime_root = Path(runtime_root).expanduser().resolve()
        self.runtime_root.mkdir(parents=True, exist_ok=True)
        os.environ["OPENMINION_HOME"] = str(self.runtime_root)
        os.environ["OPENMINION_DATA_ROOT"] = str(self.runtime_root / ".openminion")

        plugins_dir = _default_plugins_dir() if enable_plugin else None
        plugin_enabled = plugins_dir is not None
        if plugins_dir is not None:
            existing_paths = os.environ.get("OPENMINION_PLUGIN_PATHS", "").strip()
            parts = [p for p in existing_paths.split(os.pathsep) if p]
            if str(plugins_dir) not in parts:
                parts.insert(0, str(plugins_dir))
            os.environ["OPENMINION_PLUGIN_PATHS"] = os.pathsep.join(parts)

        self.config_path, self.agent_id = build_doctor_runtime_config(
            self.runtime_root,
            provider_preset=provider_preset,
            enable_cordoctor_plugin=plugin_enabled,
        )
        self.memory_store = IncidentRunbookStore(
            memory_bundle_path or (self.runtime_root / "incident_memory_bundle.json")
        )
        self.turn_timeout_seconds = turn_timeout_seconds
        self.runtime = APIRuntime.from_config_path(str(self.config_path))

    def close(self) -> None:
        self.runtime.close()

    def __enter__(self) -> "CorDoctorEngine":
        return self

    def __exit__(self, *_: object) -> None:
        self.close()

    def _loaded_cordoctor_plugin_tools(self) -> list[str]:
        inventory = self.runtime.tool_inventory_report(readiness=True)
        return sorted(
            str(t.get("name"))
            for t in inventory
            if str(t.get("name", "")).startswith("plugin.cordoctor.")
        )

    def inspect_session_timeline(self, session_id: str) -> tuple[dict[str, Any], list[dict[str, Any]], int]:
        """Extract OpenMinion 0.1.25 session timeline, durable approval history, and audit count."""
        sessions = getattr(self.runtime, "sessions", None)
        timeline_dict: dict[str, Any] = {
            "ok": True,
            "session_id": session_id,
            "event_count": 0,
            "shown_count": 0,
            "entries": [],
        }
        approvals_list: list[dict[str, Any]] = []
        if sessions is not None:
            try:
                messages = sessions.list_messages(session_id=session_id, limit=200)
                events = sessions.list_events(session_id=session_id, limit=200)
                entries = build_timeline(messages=messages, events=events)
                timeline_dict = timeline_payload(
                    session_id=session_id,
                    entries=entries,
                    total=len(entries),
                )
                grouped = group_approval_events(events)
                for item in grouped:
                    approvals_list.append(
                        dict(item) if isinstance(item, dict) else {"summary": str(item)}
                    )
            except Exception:  # noqa: BLE001
                pass

        audit_count = 0
        audit_log = getattr(self.runtime, "durable_audit_log", None)
        if audit_log is not None:
            try:
                audit_count = sum(1 for _ in audit_log.iter_records())
            except Exception:  # noqa: BLE001
                audit_count = 0

        return timeline_dict, approvals_list, audit_count

    def runtime_xray(self, *, run_stream_probe: bool = False) -> dict[str, Any]:
        """Inspect OpenMinion 0.1.25 APIRuntime posture, plugin tools, capabilities, and stream handle."""
        posture = self.runtime.runtime_posture(agent_id=self.agent_id)
        capabilities = self.runtime.capability_report(agent_id=self.agent_id)
        cap_diag = self.runtime.capability_runtime_diagnostics(agent_id=self.agent_id)
        tools_inventory = self.runtime.tool_inventory_report(readiness=True)
        plugin_tools = self._loaded_cordoctor_plugin_tools()

        report: dict[str, Any] = {
            "openminion_version": getattr(openminion, "__version__", "unknown"),
            "agent_id": self.agent_id,
            "config_path": str(self.config_path),
            "canonical_turn_path": posture.get("canonical_turn_path"),
            "registered_tool_count": len(tools_inventory),
            "cordoctor_plugin_tools": plugin_tools,
            "sample_tools": [t.get("name") for t in tools_inventory[:8]],
            "capability_keys": sorted(capabilities.keys()),
            "capability_diagnostics_keys": sorted(cap_diag.keys()),
            "durable_audit_log_active": getattr(self.runtime, "durable_audit_log", None) is not None,
            "session_timeline_supported": getattr(self.runtime, "sessions", None) is not None,
        }

        if run_stream_probe:
            handle = self.runtime.submit_turn(
                payload={
                    "message": "Reply with one concise sentence acknowledging receipt of this CorDoctor diagnostic ping.",
                    "agent_id": self.agent_id,
                    "session_id": f"xray-{uuid4().hex[:8]}",
                    "timeout_seconds": self.turn_timeout_seconds,
                    "deliver": False,
                }
            )
            chunk_kinds: list[str] = []
            for chunk in handle.stream():
                if isinstance(chunk, TurnChunk):
                    chunk_kinds.append(chunk.kind)
            turn_resp: TurnResponse = handle.result(timeout_s=self.turn_timeout_seconds)
            report["submitted_turn_probe"] = {
                "chunk_count": len(chunk_kinds),
                "chunk_kinds": sorted(set(chunk_kinds)),
                "final_text": turn_resp.final_text,
            }
        report["xray_sha256"] = canonical_sha256_digest(report)
        return report

    def run_workflow(
        self,
        workspace_dir: str | Path,
        *,
        heal: bool = False,
        approval_mode: ApprovalMode = "deny",
        interactive_approver: Callable[[str, dict[str, Any], str], bool] | None = None,
        on_stage: Callable[[str], None] | None = None,
        router_probe_url: str | None = None,
        router_probe_rounds: int = 3,
        latency_sla_ms: float = 1500.0,
        poi_min_agreement: float = 0.75,
    ) -> WorkflowOutcome:
        """Execute the full CorDoctor workflow on workspace_dir."""
        target_ws = str(Path(workspace_dir).expanduser().resolve())
        session_id = f"cordoctor-{uuid4().hex[:8]}"
        metrics: list[TurnMetric] = []
        progress_count = 0
        config_before = _read_redacted_agents_json(target_ws)

        def _notify(msg: str) -> None:
            if on_stage is not None:
                on_stage(msg)

        def _on_delta(_event: object) -> None:
            nonlocal progress_count
            progress_count += 1

        # Static workspace pre-analysis + optional live/simulated Cortensor Router PoI/SLA probe
        static_preview = analyze_workspace_config(target_ws)
        poi_probe_result: dict[str, Any] | None = None
        if router_probe_url:
            _notify(
                f"Pre-Stage PoI/SLA Probe: Probing {router_probe_url} across {router_probe_rounds} rounds..."
            )
            poi_probe_result = probe_cortensor_poi_sla_sync(
                router_probe_url,
                rounds=router_probe_rounds,
                latency_sla_ms=latency_sla_ms,
                poi_min_agreement=poi_min_agreement,
            )
            for issue in poi_probe_result.get("detected_issues", []):
                static_preview.setdefault("detected_issues", []).append(issue)
            static_preview["issue_count"] = len(static_preview.get("detected_issues", []))

        preview_codes = {
            item["code"] for item in static_preview.get("detected_issues", [])
        }
        matched_runbook = self.memory_store.find_matching_runbook(preview_codes)
        matched_id = matched_runbook["runbook_id"] if matched_runbook else None

        # ------------------------------------------------------------------
        # Stage 1: Read-Only Tool Inspection via Agent.run_stream()
        # ------------------------------------------------------------------
        _notify("Stage 1/4: Running read-only diagnostic @tool via Agent.run_stream()...")
        t0 = time.perf_counter()
        stage1_tools = [inspect_workspace_bundle]
        if router_probe_url:
            stage1_tools.append(probe_cortensor_poi_sla)

        with Agent(
            runtime=self.runtime,
            agent_id=self.agent_id,
            name="cordoctor_inspector",
            instructions=(
                "Call inspect_workspace_bundle once with the given workspace_dir "
                "and concisely list every detected issue code, .gitignore/.env status, and log error."
            ),
            tools=stage1_tools,
            forced_tools=["inspect_workspace_bundle"],
            session_id=session_id,
        ) as inspector:
            evidence_res = inspector.run_stream(
                f"Call inspect_workspace_bundle(workspace_dir={target_ws!r}) and report the findings.",
                on_delta=_on_delta,
                timeout_seconds=self.turn_timeout_seconds,
            )
            metrics.append(
                _record_metric(
                    "1_readonly_inspection",
                    evidence_res,
                    int((time.perf_counter() - t0) * 1000),
                )
            )

            # --------------------------------------------------------------
            # Stage 2: Bounded Specialist Subagent Delegation
            # --------------------------------------------------------------
            _notify("Stage 2/4: Delegating security & policy audit to bounded subagent()...")
            t1 = time.perf_counter()
            sec_schema_hint = json.dumps(SecurityAuditSummary.model_json_schema())
            sec_specialist = subagent(
                inspector,
                name="cortensor_security_auditor",
                instructions=(
                    "You are a bounded security auditor subagent. Return ONLY a raw JSON object "
                    "matching the requested schema without markdown fences."
                ),
                output_type=SecurityAuditSummary,
                timeout_seconds=int(self.turn_timeout_seconds),
            )
            try:
                sec_res = sec_specialist.run(
                    "Audit this sanitized workspace diagnostic summary for credential leaks, "
                    ".gitignore gaps, PoI integrity risks, and channel/policy risks. Return ONLY valid JSON matching "
                    f"this JSON schema: {sec_schema_hint}\n\nEvidence:\n{redact_secrets(evidence_res.text)}"
                    + (
                        f"\n\nPoI/SLA Probe Summary:\n{json.dumps(poi_probe_result)}"
                        if poi_probe_result
                        else ""
                    )
                )
                security_audit = sec_res.output
                metrics.append(
                    _record_metric(
                        "2_subagent_security_audit",
                        sec_res,
                        int((time.perf_counter() - t1) * 1000),
                    )
                )
            except AgentOutputValidationError:
                security_audit = SecurityAuditSummary(
                    secret_hygiene_ok="PLAINTEXT_API_KEY_IN_CONFIG" not in preview_codes,
                    policy_posture="Fallback assessment after subagent prose formatting",
                    risk_items=sorted(preview_codes),
                )

        # ------------------------------------------------------------------
        # Stage 3: Structured Pydantic DoctorReport Synthesis (Same Session)
        # ------------------------------------------------------------------
        _notify("Stage 3/4: Synthesizing typed Pydantic DoctorReport in shared session...")
        t2 = time.perf_counter()
        report_schema = json.dumps(DoctorReport.model_json_schema())
        runbook_context = (
            f"Matched historical MemoryBundle runbook: {json.dumps(matched_runbook)}"
            if matched_runbook
            else "No prior matching MemoryBundle runbook."
        )
        with Agent(
            runtime=self.runtime,
            agent_id=self.agent_id,
            name="cordoctor_synthesizer",
            instructions=(
                "Return ONLY a single valid JSON object conforming strictly to the DoctorReport "
                "JSON schema. Do not wrap in prose."
            ),
            output_type=DoctorReport,
            session_id=session_id,
        ) as synthesizer:
            try:
                synth_res = synthesizer.run(
                    "Produce the final DoctorReport JSON for the inspected workspace.\n"
                    f"Schema: {report_schema}\n"
                    f"Inspector Findings: {redact_secrets(evidence_res.text)}\n"
                    f"Static Check Facts: {json.dumps(static_preview)}\n"
                    + (
                        f"Cortensor PoI/SLA Probe: {json.dumps(poi_probe_result)}\n"
                        if poi_probe_result
                        else ""
                    )
                    + f"Security Subagent Audit: {security_audit.model_dump_json()}\n"
                    f"{runbook_context}\n"
                    f"Set matched_runbook_id to {json.dumps(matched_id)}."
                )
                doctor_report = synth_res.output
                metrics.append(
                    _record_metric(
                        "3_structured_report",
                        synth_res,
                        int((time.perf_counter() - t2) * 1000),
                    )
                )
            except AgentOutputValidationError:
                doctor_report = _fallback_doctor_report(static_preview, matched_id)

        outcome = WorkflowOutcome(
            workspace_dir=target_ws,
            session_id=session_id,
            evidence_summary=evidence_res.text,
            security_audit=security_audit,
            report=doctor_report,
            approval_mode=approval_mode,
            metrics=metrics,
            progress_events_count=progress_count,
            poi_probe=poi_probe_result,
            plugin_tools_loaded=self._loaded_cordoctor_plugin_tools(),
            config_before=config_before,
            config_after=config_before,
        )

        if heal and doctor_report.recommended_fix_codes:
            # ------------------------------------------------------------------
            # Stage 4: Approval-Gated Write Remediation + Post-Fix Verification
            # ------------------------------------------------------------------
            _notify(
                f"Stage 4/4: Requesting write-gated remediation (policy approval_mode={approval_mode})..."
            )
            fix_csv = ",".join(doctor_report.recommended_fix_codes)
            approval_events: list[dict[str, Any]] = []

            def _approval_gate(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
                if tool_name != "apply_workspace_remediation":
                    decision = False
                elif approval_mode == "allow_once":
                    decision = len(approval_events) == 0
                elif approval_mode == "ask" and interactive_approver is not None:
                    decision = interactive_approver(tool_name, args, approval_id)
                else:
                    decision = False

                approval_events.append(
                    {
                        "tool_name": tool_name,
                        "args": args,
                        "approval_id": approval_id,
                        "decision": "allow_once" if decision else "deny",
                    }
                )
                return decision

            t3 = time.perf_counter()
            with Agent(
                runtime=self.runtime,
                agent_id=self.agent_id,
                name="cordoctor_remediator",
                instructions=(
                    "Call apply_workspace_remediation exactly once with the provided workspace_dir "
                    "and fix_codes_csv, then report what changed."
                ),
                tools=REMEDIATION_TOOLS,
                forced_tools=["apply_workspace_remediation"],
                session_id=session_id,
            ) as remediator:
                rem_res = remediator.run(
                    f"Remediate workspace_dir={target_ws} with fix_codes_csv={fix_csv!r}.",
                    approval_callback=_approval_gate,
                    timeout_seconds=self.turn_timeout_seconds,
                )
                metrics.append(
                    _record_metric(
                        "4a_approval_gated_remediation",
                        rem_res,
                        int((time.perf_counter() - t3) * 1000),
                    )
                )

            outcome.approval_events = approval_events
            outcome.remediation_reply = rem_res.text
            was_denied = (
                rem_res.metadata.get("respond_kind") == "policy_confirmation_prompt"
                or not any(e["decision"] == "allow_once" for e in approval_events)
            )
            outcome.remediation_executed = not was_denied
            outcome.config_after = _read_redacted_agents_json(target_ws)

            if outcome.remediation_executed:
                _notify("Verifying repaired workspace in the same OpenMinion session...")
                t4 = time.perf_counter()
                post_check = analyze_workspace_config(target_ws)
                quarantine_exists = (Path(target_ws) / "router_quarantine.json").is_file()
                ver_schema = json.dumps(VerificationReport.model_json_schema())
                with Agent(
                    runtime=self.runtime,
                    agent_id=self.agent_id,
                    name="cordoctor_verifier",
                    instructions=(
                        "Return ONLY a raw JSON object without markdown fences matching the "
                        "VerificationReport schema."
                    ),
                    output_type=VerificationReport,
                    session_id=session_id,
                ) as verifier:
                    try:
                        ver_res = verifier.run(
                            "Format this post-remediation inspection JSON into a VerificationReport JSON object "
                            'with exact keys "resolved" (boolean), "overall_status" ("healthy"|"degraded"|"critical"), '
                            '"remaining_issues" (array of strings), and "verification_summary" (string).\n'
                            f"Schema: {ver_schema}\n"
                            f"Inspection result: {json.dumps(post_check)}\n"
                            f"Router quarantine directive present: {quarantine_exists}"
                        )
                        verification = ver_res.output
                        metrics.append(
                            _record_metric(
                                "4b_postfix_verification",
                                ver_res,
                                int((time.perf_counter() - t4) * 1000),
                            )
                        )
                    except AgentOutputValidationError:
                        rem_issues = [i["code"] for i in post_check.get("detected_issues", [])]
                        verification = VerificationReport(
                            resolved=len(rem_issues) == 0,
                            overall_status="healthy" if not rem_issues else "degraded",
                            remaining_issues=rem_issues,
                            verification_summary="Post-fix deterministic check completed.",
                        )

                outcome.verification = verification
                outcome.saved_runbook_id = self.memory_store.record_resolution(
                    report=doctor_report,
                    applied_fixes=doctor_report.recommended_fix_codes,
                    verified=verification.resolved,
                    session_id=session_id,
                )

        # Capture OpenMinion 0.1.25 Session Timeline, Durable Approvals, & Canonical Receipt SHA-256
        timeline_dict, durable_approvals, audit_count = self.inspect_session_timeline(session_id)
        outcome.session_timeline = timeline_dict
        outcome.durable_approvals = durable_approvals
        outcome.durable_audit_count = audit_count
        outcome.receipt_sha256 = canonical_sha256_digest(
            {
                "session_id": outcome.session_id,
                "openminion_version": outcome.openminion_version,
                "approval_mode": outcome.approval_mode,
                "remediation_executed": outcome.remediation_executed,
                "saved_runbook_id": outcome.saved_runbook_id,
                "report": outcome.report.model_dump(mode="json"),
                "security_audit": outcome.security_audit.model_dump(mode="json"),
                "poi_probe": outcome.poi_probe,
                "approval_events": outcome.approval_events,
                "verification": (
                    outcome.verification.model_dump(mode="json")
                    if outcome.verification is not None
                    else None
                ),
                "metrics": [asdict(m) for m in outcome.metrics],
            }
        )
        return outcome


def _fallback_doctor_report(
    static_preview: dict[str, Any], matched_id: str | None
) -> DoctorReport:
    findings = [
        DiagnosticFinding(
            code=item["code"],
            severity=item["severity"],  # type: ignore[arg-type]
            component=item["component"],
            evidence=item["evidence"],
            remediation_code=item["remediation_code"],
            explanation=item.get("detail", item["evidence"]),
        )
        for item in static_preview.get("detected_issues", [])
    ]
    fix_codes = list(
        dict.fromkeys(
            f.remediation_code for f in findings if f.remediation_code != "manual"
        )
    )
    return DoctorReport(
        incident_title="Workspace Configuration & Runtime Readiness Issues",
        overall_status="critical" if findings else "healthy",
        cortensor_readiness="Requires configuration remediation" if findings else "Ready",
        root_cause_summary="Static, log, and PoI diagnostics detected configuration/policy blockers.",
        findings=findings,
        recommended_fix_codes=fix_codes,
        matched_runbook_id=matched_id,
    )


__all__ = [
    "AgentOutputValidationError",
    "CorDoctorEngine",
    "ProviderError",
    "TurnMetric",
    "TurnTimeoutError",
    "WorkflowOutcome",
    "build_doctor_runtime_config",
]

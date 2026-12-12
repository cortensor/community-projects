"""OpenMinion 0.1.26 SDK orchestrator for evidence-gated repository audits."""

from __future__ import annotations

import json
import os
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from openminion import (
    APIRuntime,
    Agent,
    AgentOutputValidationError,
    MemoryBundle,
    ProviderError,
    TurnTimeoutError,
    subagent,
)
from pydantic import BaseModel, ValidationError

from minion_audit.models import (
    AuditVerdict,
    RemediationAction,
    ScanReport,
    VerifierAssessment,
)
from minion_audit.scanner import scan_repository
from minion_audit.tools import build_audit_tools


def extract_schema_valid_json(text: str, model_cls: type[BaseModel]) -> Any | None:
    """Recover the first JSON object span in ``text`` that validates against ``model_cls``.

    Works around an OpenMinion 0.1.26 bug in ``Agent._extract_json_object`` where
    prose containing an earlier unrelated JSON snippet causes ``_coerce_output``
    to fail even when a valid schema-matching JSON object appears later in the reply.
    """
    decoder = json.JSONDecoder()
    for start, ch in enumerate(text):
        if ch != "{":
            continue
        try:
            value, end = decoder.raw_decode(text[start:])
        except json.JSONDecodeError:
            continue
        if not isinstance(value, dict):
            continue
        candidate = text[start : start + end]
        try:
            return model_cls.model_validate_json(candidate)
        except ValidationError:
            continue
    return None


def _build_deterministic_fallback_verdict(report: ScanReport, note: str) -> AuditVerdict:
    crit_or_high = report.severity_counts.get("CRITICAL", 0) + report.severity_counts.get("HIGH", 0)
    if report.severity_counts.get("CRITICAL", 0) > 0:
        verdict = "BLOCK"
    elif crit_or_high > 0:
        verdict = "WARN"
    else:
        verdict = "PASS"
    remediations = [
        RemediationAction(
            priority=idx,
            rule_id=f.rule_id,
            file_path=f.file_path,
            action=f.recommendation,
        )
        for idx, f in enumerate(report.findings[:5], start=1)
    ]
    return AuditVerdict(
        release_verdict=verdict,
        risk_summary=(
            f"Scanned {report.files_scanned} files (readiness {report.readiness_score}/100): "
            f"{report.severity_counts.get('CRITICAL', 0)} critical, "
            f"{report.severity_counts.get('HIGH', 0)} high, "
            f"{report.severity_counts.get('MEDIUM', 0)} medium, "
            f"{report.severity_counts.get('LOW', 0)} low."
        ),
        critical_or_high_count=crit_or_high,
        top_remediations=remediations,
        cortensor_readiness_note=note,
    )


def render_markdown_report(
    report: ScanReport,
    verdict: AuditVerdict,
    *,
    verification: VerifierAssessment | None = None,
    follow_up_answer: str | None = None,
) -> str:
    """Format a clean Markdown audit report for policy-gated persistence."""
    lines = [
        f"# MinionAudit Report — `{report.target}`",
        "",
        f"- **Release Verdict:** `{verdict.release_verdict}`",
        f"- **Readiness Score:** `{report.readiness_score}/100`",
        f"- **Critical / High Findings:** `{verdict.critical_or_high_count}`",
        f"- **Files Scanned:** `{report.files_scanned}` (`{report.python_files_scanned}` Python, `{report.config_files_scanned}` config)",
        "",
        "## Risk Summary",
        "",
        verdict.risk_summary,
        "",
        "## Cortensor & OpenMinion Readiness",
        "",
        verdict.cortensor_readiness_note,
        "",
        "## Top Remediations",
        "",
    ]
    if verdict.top_remediations:
        for item in verdict.top_remediations:
            lines.append(
                f"{item.priority}. **`{item.rule_id}`** (`{item.file_path}`): {item.action}"
            )
    else:
        lines.append("No blocking remediations required.")

    lines.extend(["", "## Deterministic Findings", ""])
    if report.findings:
        lines.append("| Rule | Severity | Location | Finding |")
        lines.append("| --- | --- | --- | --- |")
        for f in report.findings:
            lines.append(
                f"| `{f.rule_id}` | `{f.severity}` | `{f.file_path}:{f.line}` | {f.title} |"
            )
    else:
        lines.append("No findings detected.")

    if verification is not None:
        lines.extend(
            [
                "",
                "## Bounded Subagent Cross-Check",
                "",
                f"- **Confirmed Rules:** {', '.join(verification.confirmed_rule_ids) or 'none'}",
                f"- **Suspected False Positives:** {', '.join(verification.suspected_false_positives) or 'none'}",
                f"- **Note:** {verification.verification_note}",
            ]
        )

    if follow_up_answer:
        lines.extend(["", "## Session Follow-Up (`resume=True`)", "", follow_up_answer])

    lines.append("")
    return "\n".join(lines)


@dataclass
class AuditExecutionOutcome:
    """Complete inspectable receipt of an OpenMinion 0.1.26 audit run."""

    scan_report: ScanReport
    verdict: AuditVerdict
    session_id: str
    run_id: str | None = None
    thread_id: str | None = None
    run_state: str | None = None
    provider: str | None = None
    model: str | None = None
    tool_execution_count: int = 0
    tool_verified: bool = False
    stream_event_count: int = 0
    runtime_posture_summary: dict[str, Any] = field(default_factory=dict)
    approval_events: list[dict[str, Any]] = field(default_factory=list)
    report_written_path: str | None = None
    write_turn_text: str | None = None
    verification: VerifierAssessment | None = None
    follow_up_text: str | None = None
    memory_bundle_path: str | None = None
    used_output_recovery: bool = False


def run_openminion_audit(
    target_path: str | Path,
    *,
    config_path: str | Path,
    agent_id: str | None = None,
    session_id: str = "minion-audit-session",
    report_path: str | Path | None = None,
    approve_write: bool = False,
    verify_with_subagent: bool = False,
    follow_up_prompt: str | None = None,
    export_memory_path: str | Path | None = None,
    on_progress: Callable[[str], None] | None = None,
    timeout_seconds: float = 120.0,
) -> AuditExecutionOutcome:
    """Execute the full multi-stage OpenMinion 0.1.26 SDK audit workflow.

    Building blocks exercised:
    - ``APIRuntime`` (application-owned runtime, ``runtime_posture()``, isolated state)
    - ``@tool(min_scope="READ_ONLY", idempotent=True)`` + ``forced_tools``
    - ``Agent.run_stream(on_delta=...)`` + Pydantic ``output_type=AuditVerdict``
    - Bounded ``subagent()`` verification (with explicit workaround for #949)
    - ``@tool(min_scope="WRITE_SAFE", idempotent=False)`` gated by ``approval_callback``
    - Multi-turn session continuity (``resume=True`` / ``thread_id``)
    - Portable ``MemoryBundle`` export
    """
    target = Path(target_path).resolve()
    cfg = Path(config_path).resolve()
    report_dest = Path(report_path).resolve() if report_path else None
    tools, tool_state = build_audit_tools(target, report_dest)

    def _emit(msg: str) -> None:
        if on_progress is not None:
            on_progress(msg)

    stream_events = 0

    def _on_delta(event: object) -> None:
        nonlocal stream_events
        stream_events += 1
        kind = getattr(event, "kind", None) or (
            event.get("kind") if isinstance(event, dict) else type(event).__name__
        )
        if stream_events <= 5 or stream_events % 10 == 0:
            _emit(f"stream event #{stream_events}: {kind}")

    approval_events: list[dict[str, Any]] = []

    def _approval_callback(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        decision = bool(approve_write and tool_name == "write_audit_report")
        approval_events.append(
            {
                "tool_name": tool_name,
                "approval_id": approval_id,
                "decision": "ALLOW" if decision else "DENY",
                "arg_keys": sorted(args.keys()),
            }
        )
        _emit(
            f"policy approval_callback: tool={tool_name} id={approval_id} -> "
            f"{'ALLOW' if decision else 'DENY'}"
        )
        return decision

    # Isolate OpenMinion home/data roots into a temporary directory unless caller set them
    prev_home = os.environ.get("OPENMINION_HOME")
    prev_data = os.environ.get("OPENMINION_DATA_ROOT")
    temp_ctx = tempfile.TemporaryDirectory(prefix="minion_audit_om_")
    try:
        if not prev_home:
            os.environ["OPENMINION_HOME"] = str(Path(temp_ctx.name) / "home")
        if not prev_data:
            os.environ["OPENMINION_DATA_ROOT"] = str(Path(temp_ctx.name) / "data")

        _emit("Bootstrapping APIRuntime...")
        runtime = APIRuntime.from_config_path(str(cfg), logging_mode="interactive")
        try:
            posture = runtime.runtime_posture(agent_id=agent_id)
            posture_summary = {
                "agent_id": posture.get("agent_id") or agent_id or "default",
                "keys": sorted(posture.keys())[:10],
            }

            collector_instructions = (
                "You are MinionAudit's evidence-gathering agent. "
                "Call scan_repository_findings first to collect exact line-numbered AST and config findings. "
                "Summarize the most severe findings concisely in plain English prose (do not emit raw JSON)."
            )

            read_tools = [t for t in tools if getattr(t, "tool_decl", None) and t.tool_decl.name != "write_audit_report"]
            used_recovery = False
            verdict: AuditVerdict

            with Agent(
                runtime=runtime,
                agent_id=agent_id,
                name="minion-auditor",
                instructions=collector_instructions,
                tools=read_tools,
                forced_tools=["scan_repository_findings"],
                session_id=session_id,
            ) as auditor:
                _emit("Stage 1: Running tool-backed evidence Agent (forced_tools + run_stream)...")
                evidence_res = auditor.run_stream(
                    f"Scan target repository '{target.name}' with scan_repository_findings and summarize the key security and OpenMinion SDK risks in 3-5 sentences.",
                    on_delta=_on_delta,
                    timeout_seconds=timeout_seconds,
                )
                run_id = evidence_res.run_id
                thread_id = evidence_res.thread_id
                run_state = evidence_res.run_state
                metadata = dict(evidence_res.metadata)
                scan_report: ScanReport = tool_state["scan_report"] or scan_repository(target)

                # Stage 2: Dedicated structured-output synthesis turn (tools=[])
                # Separating tool execution from JSON output avoids OpenMinion 0.1.26
                # issue #1087 where _decode_bridge_json_like breaks ClosureJudgment.final_answer
                # when a tool-using turn emits a JSON object as its final answer.
                _emit("Stage 2: Synthesizing Pydantic-validated AuditVerdict (output_type=AuditVerdict)...")
                compact_findings = [
                    {
                        "rule_id": f.rule_id,
                        "severity": f.severity,
                        "file_path": f.file_path,
                        "line": f.line,
                        "title": f.title,
                        "recommendation": f.recommendation,
                    }
                    for f in scan_report.findings[:12]
                ]
                synthesizer_instructions = (
                    "You are MinionAudit's structured verdict synthesizer. "
                    "Return ONLY one valid JSON object matching keys: "
                    'release_verdict ("PASS"|"WARN"|"BLOCK"), risk_summary (str), '
                    "critical_or_high_count (int), top_remediations (list of "
                    "{priority:int, rule_id:str, file_path:str, action:str}, max 5), "
                    "cortensor_readiness_note (str)."
                )
                with Agent(
                    runtime=runtime,
                    agent_id=agent_id,
                    name="verdict-synthesizer",
                    instructions=synthesizer_instructions,
                    tools=[],
                    output_type=AuditVerdict,
                    session_id=f"{session_id}-verdict",
                ) as synthesizer:
                    synth_prompt = (
                        f"Repository: {scan_report.target} (readiness_score={scan_report.readiness_score}/100, "
                        f"severity_counts={json.dumps(scan_report.severity_counts)})\n"
                        f"Evidence findings:\n{json.dumps(compact_findings, ensure_ascii=True)}\n"
                        f"Analyst summary:\n{evidence_res.text[:800]}\n\n"
                        "Return ONLY the raw JSON object for AuditVerdict."
                    )
                    try:
                        synth_res = synthesizer.run(synth_prompt, timeout_seconds=timeout_seconds)
                        verdict = synth_res.output
                        if not metadata.get("provider") and synth_res.metadata.get("provider"):
                            metadata["provider"] = synth_res.metadata.get("provider")
                        if not metadata.get("model") and synth_res.metadata.get("model"):
                            metadata["model"] = synth_res.metadata.get("model")
                    except AgentOutputValidationError as exc:
                        recovered = extract_schema_valid_json(exc.raw_text, AuditVerdict)
                        if recovered is not None:
                            verdict = recovered
                            used_recovery = True
                        else:
                            verdict = _build_deterministic_fallback_verdict(
                                scan_report,
                                note=(
                                    "Structured output did not parse into AuditVerdict JSON "
                                    "(expected in offline echo mode); deterministic AST/config verdict preserved."
                                ),
                            )
                            used_recovery = True

                # Optional Stage 3: Bounded subagent cross-check
                verification: VerifierAssessment | None = None
                if verify_with_subagent and scan_report.findings:
                    _emit("Stage 3: Spawning bounded read-only verifier subagent...")
                    verifier_instructions = (
                        "You are an independent read-only audit verifier. Cross-check the supplied "
                        "findings and return ONLY raw JSON with keys: confirmed_rule_ids (list[str]), "
                        "suspected_false_positives (list[str]), verification_note (str)."
                    )
                    verifier = subagent(
                        auditor,
                        name="policy-verifier",
                        instructions=verifier_instructions,
                        tools=[],
                        output_type=VerifierAssessment,
                        timeout_seconds=int(min(timeout_seconds, 90)),
                    )
                    # Workaround for OpenMinion 0.1.26 issue #949: subagent() drops parent.agent_id
                    if auditor.agent_id and not verifier.agent_id:
                        verifier.agent_id = auditor.agent_id

                    brief = json.dumps(
                        {
                            "target": scan_report.target,
                            "findings": [
                                {
                                    "rule_id": f.rule_id,
                                    "severity": f.severity,
                                    "file_path": f.file_path,
                                    "line": f.line,
                                    "title": f.title,
                                }
                                for f in scan_report.findings[:8]
                            ],
                        },
                        ensure_ascii=True,
                    )
                    try:
                        v_res = verifier.run(
                            f"Verify these deterministic findings for false positives and reply ONLY with VerifierAssessment JSON:\n{brief}",
                            timeout_seconds=min(timeout_seconds, 90),
                        )
                        verification = v_res.output
                    except AgentOutputValidationError as exc:
                        recovered_v = extract_schema_valid_json(exc.raw_text, VerifierAssessment)
                        verification = recovered_v or VerifierAssessment(
                            confirmed_rule_ids=sorted({f.rule_id for f in scan_report.findings}),
                            suspected_false_positives=[],
                            verification_note="Verifier completed with prose reply; deterministic AST findings retained.",
                        )
                    except (ProviderError, TurnTimeoutError) as exc:
                        verification = VerifierAssessment(
                            confirmed_rule_ids=sorted({f.rule_id for f in scan_report.findings}),
                            suspected_false_positives=[],
                            verification_note=f"Verifier skipped due to runtime error: {exc}",
                        )

                # Optional Stage 4: Multi-turn session continuity (resume=True)
                follow_up_text: str | None = None
                if follow_up_prompt:
                    _emit("Stage 4: Running multi-turn follow-up on same session (resume=True)...")
                    f_res = auditor.run(
                        follow_up_prompt,
                        session_id=session_id,
                        thread_id=thread_id,
                        resume=thread_id is None,
                        timeout_seconds=timeout_seconds,
                    )
                    follow_up_text = f_res.text

            # Optional Stage 5: Policy-gated write_audit_report via approval_callback
            write_turn_text: str | None = None
            if report_dest is not None:
                _emit(
                    f"Stage 5: Invoking policy-gated write_audit_report (approve_write={approve_write})..."
                )
                tool_state["report_markdown_template"] = render_markdown_report(
                    scan_report,
                    verdict,
                    verification=verification,
                    follow_up_answer=follow_up_text,
                )
                write_tools = [t for t in tools if getattr(t, "tool_decl", None) and t.tool_decl.name == "write_audit_report"]
                with Agent(
                    runtime=runtime,
                    agent_id=agent_id,
                    name="report-writer",
                    instructions=(
                        "Call write_audit_report once with a concise 1-sentence executive_note summarizing "
                        "the audit verdict, then state whether the write succeeded or was denied by policy."
                    ),
                    tools=write_tools,
                    forced_tools=["write_audit_report"],
                    session_id=f"{session_id}-write",
                ) as writer:
                    w_res = writer.run(
                        f"Persist the audit report for {scan_report.target} (verdict={verdict.release_verdict}, "
                        f"critical_or_high={verdict.critical_or_high_count}) using write_audit_report.",
                        approval_callback=_approval_callback,
                        timeout_seconds=timeout_seconds,
                    )
                    write_turn_text = w_res.text

            # Optional Stage 5: Portable MemoryBundle export
            memory_bundle_out: str | None = None
            if export_memory_path is not None:
                bundle_dest = Path(export_memory_path).resolve()
                bundle_dest.parent.mkdir(parents=True, exist_ok=True)
                bundle = MemoryBundle(
                    items=[
                        {
                            "kind": "audit_finding",
                            "rule_id": f.rule_id,
                            "severity": f.severity,
                            "file_path": f.file_path,
                            "line": f.line,
                            "title": f.title,
                        }
                        for f in scan_report.findings
                    ],
                    metadata={
                        "source": "minion-audit",
                        "target": scan_report.target,
                        "release_verdict": verdict.release_verdict,
                        "readiness_score": scan_report.readiness_score,
                        "session_id": session_id,
                    },
                )
                bundle_dest.write_text(bundle.to_json() + "\n", encoding="utf-8")
                memory_bundle_out = str(bundle_dest)

            return AuditExecutionOutcome(
                scan_report=scan_report,
                verdict=verdict,
                session_id=str(metadata.get("session_id") or session_id),
                run_id=run_id,
                thread_id=thread_id,
                run_state=run_state,
                provider=str(metadata.get("provider") or "") or None,
                model=str(metadata.get("model") or "") or None,
                tool_execution_count=int(metadata.get("tool_execution_count") or 0),
                tool_verified=bool(metadata.get("tool_verified", False)),
                stream_event_count=stream_events,
                runtime_posture_summary=posture_summary,
                approval_events=approval_events,
                report_written_path=tool_state["report_written_path"],
                write_turn_text=write_turn_text,
                verification=verification,
                follow_up_text=follow_up_text,
                memory_bundle_path=memory_bundle_out,
                used_output_recovery=used_recovery,
            )
        finally:
            runtime.close()
    finally:
        if prev_home is None:
            os.environ.pop("OPENMINION_HOME", None)
        else:
            os.environ["OPENMINION_HOME"] = prev_home
        if prev_data is None:
            os.environ.pop("OPENMINION_DATA_ROOT", None)
        else:
            os.environ["OPENMINION_DATA_ROOT"] = prev_data
        temp_ctx.cleanup()

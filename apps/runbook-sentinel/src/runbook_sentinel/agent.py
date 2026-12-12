"""OpenMinion 0.1.26 agent orchestration for Runbook Sentinel."""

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
    MemoryBundle,
    ProviderError,
    TurnTimeoutError,
    subagent,
)
from openminion.modules.memory.portability import (
    export_bundle,
    import_bundle,
    load_bundle,
    save_bundle,
)

from .evidence import AuditStore, EvidenceLedger
from .grounding import (
    build_deterministic_fallback_report,
    extract_report_from_text,
    render_markdown_report,
    verify_report_grounding,
)
from .models import TriageReport
from .tools import SentinelToolkit, build_sentinel_toolkit

ApprovalHandler = Callable[[str, dict[str, Any], str], bool]

_TRIAGE_INSTRUCTIONS = (
    "You are Runbook Sentinel, a DevOps reliability triage agent. "
    "Use your read-only tools (inspect_git_history, triage_ci_log, verify_runbook_commands, "
    "probe_openminion_config) to gather concrete facts. "
    "Do not invent commit hashes, file paths, or environment variable names. "
    "Respond ONLY with a single JSON object matching TriageReport schema: "
    "{verdict: 'BLOCK'|'WARN'|'PASS', summary: str, root_causes: [str], "
    "remediations: [{priority: 'P0'|'P1'|'P2', title: str, target: str, rationale: str, evidence_ref: str}], "
    "verified_by_subagent: bool, grounded: bool, fallback_used: bool}."
)

_VERIFIER_INSTRUCTIONS = (
    "You are the Runbook Sentinel Evidence Verifier subagent. "
    "Call verify_ledger_claims once and verify whether every root cause and remediation "
    "in the draft report matches recorded EvidenceLedger entries. "
    'Respond with JSON: {"verified": true|false, "note": "..."}.'
)


@dataclass(frozen=True)
class TriageExecutionOutcome:
    """Complete result returned by a Runbook Sentinel triage run."""

    request_id: str
    session_id: str
    run_id: str
    result_id: str
    report: TriageReport
    markdown_report: str
    evidence_count: int
    evidence_ids: list[str]
    write_approved: bool
    report_path: str
    summary_json_path: str
    grounding_reasons: list[str] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)
    followup_chunks: list[str] = field(default_factory=list)
    followup_reply: str = ""
    memory_bundle_path: str = ""


class RunbookSentinel:
    """Coordinates OpenMinion APIRuntime, Agent, subagent, approval gate, and MemoryBundle."""

    def __init__(
        self,
        *,
        config_path: str | Path,
        home_root: str | Path | None = None,
        data_root: str | Path | None = None,
        db_path: str | Path | None = None,
        runtime: APIRuntime | None = None,
    ) -> None:
        self.config_path = Path(config_path).expanduser().resolve()
        self._owns_runtime = runtime is None
        if runtime is not None:
            self.runtime = runtime
        else:
            kwargs: dict[str, Any] = {}
            if home_root is not None:
                kwargs["home_root"] = str(Path(home_root).expanduser().resolve())
            if data_root is not None:
                kwargs["data_root"] = str(Path(data_root).expanduser().resolve())
            self.runtime = APIRuntime.from_config_path(str(self.config_path), **kwargs)

        default_db = (
            Path(db_path).expanduser().resolve()
            if db_path is not None
            else self.config_path.parent / "runbook_sentinel_state.db"
        )
        self.store = AuditStore(default_db)

    def close(self) -> None:
        if self._owns_runtime:
            self.runtime.close()

    def __enter__(self) -> "RunbookSentinel":
        return self

    def __exit__(self, *_args: Any) -> None:
        self.close()

    def run_triage(
        self,
        *,
        repo_path: Path,
        ci_log_path: Path | None = None,
        doc_file: str = "README.md",
        output_dir: Path | None = None,
        request_id: str | None = None,
        session_id: str | None = None,
        timeout_seconds: float = 120.0,
        approval_callback: ApprovalHandler | None = None,
        run_followup_stream: bool = True,
        save_memory_bundle: bool = True,
    ) -> TriageExecutionOutcome:
        resolved_repo = repo_path.expanduser().resolve()
        resolved_output = (
            output_dir or (resolved_repo / "triage_output")
        ).expanduser().resolve()
        req_id = (request_id or f"req-{uuid4().hex[:10]}").strip()
        sess_id = (session_id or f"sentinel-{uuid4().hex[:10]}").strip()

        existing = self.store.create_or_get(
            request_id=req_id,
            repo_path=str(resolved_repo),
            session_id=sess_id,
        )
        ledger = EvidenceLedger()
        toolkit = build_sentinel_toolkit(
            ledger=ledger,
            repo_root=resolved_repo,
            default_ci_log=ci_log_path,
            default_config_path=self.config_path,
            output_dir=resolved_output,
        )

        primary = Agent(
            name="RunbookSentinel",
            agent_id="default",
            instructions=_TRIAGE_INSTRUCTIONS,
            runtime=self.runtime,
            tools=toolkit.read_only_tools,
            session_id=existing.session_id,
        )

        prompt = self._build_triage_prompt(
            repo_path=resolved_repo,
            ci_log_path=ci_log_path,
            doc_file=doc_file,
        )

        raw_stats: dict[str, Any] = {}
        run_id = ""
        result_id = ""
        draft_report: TriageReport | None = None
        grounding_reasons: list[str] = []
        fallback_used = False

        try:
            turn1 = primary.run(prompt, timeout_seconds=timeout_seconds)
            run_id = turn1.run_id or ""
            result_id = turn1.id or ""
            raw_stats = dict(turn1.stats or {})
            draft_report = extract_report_from_text(turn1.text)
        except (ProviderError, TurnTimeoutError, AgentOutputValidationError) as exc:
            grounding_reasons.append(f"primary_turn_error:{type(exc).__name__}")

        if not ledger.entries:
            self._collect_deterministic_baseline(
                toolkit=toolkit,
                ci_log_path=ci_log_path,
                doc_file=doc_file,
            )

        if draft_report is not None:
            check = verify_report_grounding(draft_report, ledger)
            if not check.passed:
                grounding_reasons.extend(check.reasons)
                draft_report = self._run_correction_turn(
                    primary=primary,
                    ledger=ledger,
                    reasons=check.reasons,
                    timeout_seconds=timeout_seconds,
                )
                if draft_report is not None:
                    recheck = verify_report_grounding(draft_report, ledger)
                    if not recheck.passed:
                        grounding_reasons.extend(recheck.reasons)
                        draft_report = None

        verified_by_subagent = self._verify_with_subagent(
            primary=primary,
            toolkit=toolkit,
            draft=draft_report,
            timeout_seconds=max(15, int(timeout_seconds)),
        )

        if draft_report is None:
            fallback_used = True
            report = build_deterministic_fallback_report(
                ledger,
                verified_by_subagent=verified_by_subagent,
                fallback_used=True,
            )
        else:
            report = draft_report.model_copy(
                update={
                    "verified_by_subagent": verified_by_subagent,
                    "grounded": True,
                    "fallback_used": False,
                }
            )

        markdown = render_markdown_report(
            report,
            ledger,
            session_id=existing.session_id,
            run_id=run_id,
        )

        write_approved, md_path, json_path = self._attempt_gated_write(
            toolkit=toolkit,
            markdown=markdown,
            report=report,
            output_dir=resolved_output,
            session_id=existing.session_id,
            timeout_seconds=timeout_seconds,
            approval_callback=approval_callback,
        )

        followup_chunks: list[str] = []
        followup_reply = ""
        if run_followup_stream:
            followup_chunks, followup_reply = self._run_streamed_followup(
                session_id=existing.session_id,
                verdict=report.verdict,
                timeout_seconds=timeout_seconds,
            )

        bundle_path = ""
        if save_memory_bundle:
            bundle_path = str(
                self.export_incident_bundle(
                    output_path=resolved_output / "incident_memory_bundle.json",
                    report=report,
                    ledger=ledger,
                    session_id=existing.session_id,
                )
            )

        evidence_digest = ledger.entries[-1].digest if ledger.entries else ""
        if existing.status == "pending":
            self.store.complete(
                req_id,
                run_id=run_id,
                result_id=result_id,
                verdict=report.verdict,
                report_path=md_path,
                evidence_digest=evidence_digest,
            )

        return TriageExecutionOutcome(
            request_id=req_id,
            session_id=existing.session_id,
            run_id=run_id,
            result_id=result_id,
            report=report,
            markdown_report=markdown,
            evidence_count=len(ledger.entries),
            evidence_ids=[entry.evidence_id for entry in ledger.entries],
            write_approved=write_approved,
            report_path=md_path,
            summary_json_path=json_path,
            grounding_reasons=sorted(set(grounding_reasons)),
            stats=raw_stats,
            followup_chunks=followup_chunks,
            followup_reply=followup_reply,
            memory_bundle_path=bundle_path,
        )

    def _build_triage_prompt(
        self,
        *,
        repo_path: Path,
        ci_log_path: Path | None,
        doc_file: str,
    ) -> str:
        ci_note = str(ci_log_path.name) if ci_log_path is not None else "ci.log"
        return (
            f"Triage repository at '{repo_path.name}'. "
            f"Run inspect_git_history, triage_ci_log(log_path='{ci_note}'), "
            f"verify_runbook_commands(doc_file='{doc_file}'), and probe_openminion_config. "
            "Then return a JSON TriageReport grounded strictly in those tool results."
        )

    def _collect_deterministic_baseline(
        self,
        *,
        toolkit: SentinelToolkit,
        ci_log_path: Path | None,
        doc_file: str,
    ) -> None:
        toolkit.inspect_git_history(repo_path=".", max_commits=10)
        toolkit.triage_ci_log(log_path=str(ci_log_path) if ci_log_path else "ci.log")
        toolkit.verify_runbook_commands(repo_path=".", doc_file=doc_file)
        toolkit.probe_openminion_config(config_path=".openminion/agents.json")

    def _run_correction_turn(
        self,
        *,
        primary: Agent[Any, Any],
        ledger: EvidenceLedger,
        reasons: list[str],
        timeout_seconds: float,
    ) -> TriageReport | None:
        evidence_json = json.dumps(ledger.summary_payload(), sort_keys=True)
        correction_prompt = (
            "Your draft TriageReport failed grounding checks "
            f"({', '.join(reasons)}). Rewrite ONLY using facts from this EvidenceLedger:\n"
            f"{evidence_json}"
        )
        try:
            correction = primary.run(correction_prompt, timeout_seconds=timeout_seconds)
            return extract_report_from_text(correction.text)
        except (ProviderError, TurnTimeoutError, AgentOutputValidationError):
            return None

    def _verify_with_subagent(
        self,
        *,
        primary: Agent[Any, Any],
        toolkit: SentinelToolkit,
        draft: TriageReport | None,
        timeout_seconds: int,
    ) -> bool:
        try:
            verifier = subagent(
                primary,
                name="evidence_verifier",
                instructions=_VERIFIER_INSTRUCTIONS,
                tools=[toolkit.verify_ledger_claims],
                timeout_seconds=max(10, timeout_seconds),
            )
            draft_json = draft.model_dump_json() if draft is not None else "{}"
            result = verifier.run(
                f"Call verify_ledger_claims and audit this draft:\n{draft_json}",
                timeout_seconds=float(timeout_seconds),
            )
            return "true" in result.text.lower() or "verified" in result.text.lower()
        except Exception:
            return False

    def _attempt_gated_write(
        self,
        *,
        toolkit: SentinelToolkit,
        markdown: str,
        report: TriageReport,
        output_dir: Path,
        session_id: str,
        timeout_seconds: float,
        approval_callback: ApprovalHandler | None,
    ) -> tuple[bool, str, str]:
        approved_events: list[bool] = []
        target_md = output_dir / "remediation_report.md"
        target_json = output_dir / "triage_summary.json"

        def _wrapped_approval(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
            decision = (
                bool(approval_callback(tool_name, args, approval_id))
                if approval_callback is not None
                else False
            )
            approved_events.append(decision)
            return decision

        writer = Agent(
            name="ReportWriter",
            agent_id="default",
            instructions=(
                "Persist the verified report using write_remediation_report with the "
                "exact markdown and json payloads provided."
            ),
            runtime=self.runtime,
            tools=[toolkit.write_remediation_report],
            forced_tools=["write_remediation_report"],
            session_id=f"{session_id}-write",
        )
        prompt = (
            "Save the verified report via write_remediation_report "
            "(report_filename='remediation_report.md', markdown_content=MARKDOWN_REPORT, json_summary=JSON_SUMMARY).\n"
            f"MARKDOWN_REPORT:\n{markdown}\n"
            f"JSON_SUMMARY:\n{report.model_dump_json()}"
        )
        try:
            writer.run(
                prompt,
                timeout_seconds=timeout_seconds,
                approval_callback=_wrapped_approval,
            )
        except (ProviderError, TurnTimeoutError):
            return False, "", ""

        wrote = bool(approved_events and approved_events[-1] and target_md.exists())
        return (
            wrote,
            str(target_md) if wrote else "",
            str(target_json) if (wrote and target_json.exists()) else "",
        )

    def _run_streamed_followup(
        self,
        *,
        session_id: str,
        verdict: str,
        timeout_seconds: float,
    ) -> tuple[list[str], str]:
        try:
            handle = self.runtime.submit_turn(
                payload={
                    "message": f"Confirm next operator step for verdict={verdict}.",
                    "session_id": f"{session_id}-stream",
                    "deliver": False,
                    "allowed_tools": [],
                    "timeout_seconds": timeout_seconds,
                }
            )
            kinds = [chunk.kind for chunk in handle.stream(timeout_s=min(15.0, float(timeout_seconds)))]
            response = handle.result(timeout_s=timeout_seconds)
            return kinds, response.final_text
        except Exception:
            return [], ""

    def export_incident_bundle(
        self,
        *,
        output_path: Path,
        report: TriageReport,
        ledger: EvidenceLedger,
        session_id: str,
    ) -> Path:
        """Persist portable incident memory using openminion.MemoryBundle."""
        items = [
            {
                "kind": "triage_verdict",
                "verdict": report.verdict,
                "summary": report.summary,
                "root_causes": report.root_causes,
            },
            *[
                {
                    "kind": "evidence",
                    "evidence_id": entry.evidence_id,
                    "tool_name": entry.tool_name,
                    "digest": entry.digest,
                }
                for entry in ledger.entries
            ],
        ]
        bundle: MemoryBundle = export_bundle(
            items,
            metadata={"session_id": session_id, "app": "runbook-sentinel"},
        )
        output_path.parent.mkdir(parents=True, exist_ok=True)
        save_bundle(bundle, output_path)
        loaded = load_bundle(output_path)
        import_bundle(loaded, trust_mode="candidate")
        return output_path

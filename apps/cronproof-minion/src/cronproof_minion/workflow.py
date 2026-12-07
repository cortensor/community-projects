"""End-to-end CronProof Minion orchestration on OpenMinion 0.1.25.

Combines:
1. OpenMinion CronScheduler + SQLite TaskManager (with typed CronError retries, avoiding #1027)
2. OpenMinion tools.fetch (HEAD + GET with safe handling for #1025 duplicate Content-Length)
3. ProofCron pre-run commitment, deterministic invariants, and signed hash-chained receipts
4. OpenMinion Agent + @tool + Handoff -> TriageAgent(output_type=IncidentVerdict)
5. TraceVault bidirectional forward-drop & reverse claim-grounding audit
"""

from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from typing import Any
from uuid import uuid4

from openminion import Agent, Handoff, tool
from openminion.modules.llm.providers.cortensor.adapter import CortensorProvider
from openminion.modules.llm.providers.openai.adapter import OpenAIProvider
from openminion.modules.llm.schemas import LLMRequest, Message
from openminion.modules.session.storage.repository import create_sqlite_cron_repository
from openminion.modules.task import TaskManager
from openminion.modules.task.scheduling import CronError
from openminion.services.cron.scheduler import CronExecutionResult, CronScheduler

from .fetch_probe import probe_endpoint_with_openminion_fetch
from .models import (
    CronProofRunOutcome,
    IncidentVerdict,
    InvariantReport,
    ProbeSnapshot,
    ProbeTarget,
    SignedReceipt,
)
from .proofcron_engine import (
    ReceiptLedger,
    compute_pre_run_commitment,
    evaluate_invariants,
)
from .providers import (
    LocalDeterministicOpenAIServer,
    ProviderSpec,
    build_provider_spec,
    write_agents_config,
)
from .tracevault_engine import audit_handoff_grounding


def _extract_verdict(result: Any) -> IncidentVerdict:
    """Extract validated IncidentVerdict from OpenMinion RunResult (parsed or JSON text)."""
    parsed = getattr(result, "parsed", None)
    if isinstance(parsed, IncidentVerdict):
        return parsed
    if isinstance(parsed, dict):
        return IncidentVerdict.model_validate(parsed)

    text = str(getattr(result, "text", "") or "").strip()
    if text:
        # Strip optional markdown code fences
        fenced = re.search(r"```(?:json)?\s*(\{[\s\S]*?\})\s*```", text)
        candidate = fenced.group(1) if fenced else text
        try:
            return IncidentVerdict.model_validate_json(candidate)
        except Exception:  # noqa: BLE001
            # Search for the last JSON object in text (common after handoff narration)
            matches = list(re.finditer(r"\{[\s\S]*\}", candidate))
            for match in reversed(matches):
                try:
                    return IncidentVerdict.model_validate_json(match.group(0))
                except Exception:  # noqa: BLE001
                    continue

    raise ValueError(f"TriageAgent did not return a valid IncidentVerdict JSON: {text[:300]!r}")


def _run_multi_agent_triage(
    *,
    spec: ProviderSpec,
    target: ProbeTarget,
    run_id: str,
    scheduled_at_utc: str,
    ledger: ReceiptLedger,
    precomputed: tuple[ProbeSnapshot, InvariantReport, SignedReceipt] | None = None,
) -> tuple[
    ProbeSnapshot,
    InvariantReport,
    SignedReceipt,
    IncidentVerdict,
    list[str],
    bool,
]:
    """Run OpenMinion multi-agent Monitor -> Handoff -> Triage (or single-turn live Triage)."""
    state: dict[str, Any] = {
        "commitment": compute_pre_run_commitment(
            target, run_id=run_id, scheduled_at_utc=scheduled_at_utc
        ),
        "probe": None,
        "invariants": None,
        "receipt": None,
        "handoff_approved": False,
    }
    if precomputed is not None:
        state["probe"], state["invariants"], state["receipt"] = precomputed

    with TemporaryDirectory(prefix="cronproof_agents_") as tmp:
        cfg_path = write_agents_config(spec, Path(tmp))

        triage_instructions = (
            "You are the CronProof Triage Specialist. Given observed HTTP probe evidence, "
            "ProofCron invariant results, and a signed receipt hash, produce ONLY a strict "
            "JSON object matching IncidentVerdict:\n"
            "{\n"
            '  "status": "healthy" | "degraded" | "silent_failure" | "retryable_outage" | "critical",\n'
            '  "severity": "none" | "low" | "medium" | "high" | "critical",\n'
            '  "root_cause": "concise evidence-backed explanation citing observed HTTP status and failed invariants",\n'
            '  "recommended_action": "concrete next operational action",\n'
            '  "handoff_summary": "concise factual summary citing HTTP status, every failed invariant name if any, and exact 12-char receipt hash prefix",\n'
            '  "evidence_citations": ["HTTP <status>", "receipt:<12-char-prefix>", ...],\n'
            '  "receipt_hash_prefix": "<exact first 12 hex chars of receipt_hash>"\n'
            "}\n"
            "STRICT GROUNDING RULES: Never claim the endpoint is healthy or that all invariants "
            "passed when all_passed is false. Always cite the exact observed HTTP status, exact "
            "failed invariant names, and exact first 12 hex characters of receipt_hash."
        )

        triage_agent = Agent(
            config_path=str(cfg_path),
            agent_id="triage",
            instructions=triage_instructions,
            output_type=IncidentVerdict,
        )

        # Single-LLM-call live mode (ideal for free rate-limited providers like Pollinations)
        if spec.live_triage_only:
            if precomputed is None:
                snap = probe_endpoint_with_openminion_fetch(target)
                inv = evaluate_invariants(
                    target,
                    snap,
                    pre_run_commitment_sha256=state["commitment"],
                )
                verdict_tag = (
                    "healthy"
                    if inv.all_passed
                    else ("silent_failure" if inv.silent_failure_detected else "failed")
                )
                rcpt = ledger.append(
                    run_id=run_id,
                    snapshot=snap,
                    report=inv,
                    verdict_status=verdict_tag,
                )
                state["probe"], state["invariants"], state["receipt"] = snap, inv, rcpt

            snap = state["probe"]
            inv = state["invariants"]
            rcpt = state["receipt"]
            evidence_bundle = {
                "probe": {
                    "url": snap.url,
                    "get_status": snap.get_status,
                    "head_status": snap.head_status,
                    "head_error": snap.head_error,
                    "content_type": snap.content_type,
                    "body_bytes": snap.body_bytes,
                    "body_preview": snap.body_preview[:160],
                    "latency_ms": snap.latency_ms,
                },
                "invariants": {
                    "all_passed": inv.all_passed,
                    "silent_failure_detected": inv.silent_failure_detected,
                    "retryable": inv.retryable,
                    "failed_invariants": inv.failed_invariants,
                },
                "receipt": {
                    "receipt_id": rcpt.receipt_id,
                    "receipt_hash": rcpt.receipt_hash,
                    "receipt_hash_prefix": rcpt.receipt_hash[:12],
                    "pre_run_commitment_sha256": rcpt.pre_run_commitment_sha256,
                },
            }
            prompt = (
                "Analyze this observed CronProof monitoring bundle and return ONLY the valid "
                "IncidentVerdict JSON object:\n"
                + json.dumps(evidence_bundle, indent=2)
            )
            provider_cfg = dict(spec.config_dict["providers"][spec.provider_key])
            provider_impl: Any = (
                CortensorProvider()
                if spec.provider_key == "cortensor"
                else OpenAIProvider()
            )
            llm_req = LLMRequest(
                provider=spec.provider_key,
                model=spec.model,
                messages=[
                    Message(role="system", content=triage_instructions),
                    Message(role="user", content=prompt),
                ],
                temperature=0.0,
                max_output_tokens=600,
            )
            llm_resp = provider_impl.complete(llm_req, provider_cfg)
            if not llm_resp.ok:
                err_msg = (
                    getattr(llm_resp.error, "message", None)
                    or str(llm_resp.error or "provider request failed")
                )
                raise RuntimeError(
                    f"OpenMinion {spec.provider_key} provider error: {err_msg}"
                )
            verdict = _extract_verdict(type("_Resp", (), {"text": llm_resp.output_text})())
            return (
                snap,
                inv,
                rcpt,
                verdict,
                ["fetch.head", "fetch.get", "proofcron.invariants", "proofcron.receipt", "triage.verdict"],
                False,
            )

        # Full Multi-Agent Monitor -> @tools -> Handoff -> TriageAgent flow
        @tool
        def probe_endpoint_http() -> dict[str, Any]:
            """Probe the configured monitoring target via OpenMinion fetch.head and fetch.get."""
            if state["probe"] is None:
                state["probe"] = probe_endpoint_with_openminion_fetch(target)
            return state["probe"].model_dump(mode="json")

        @tool
        def evaluate_proofcron_invariants() -> dict[str, Any]:
            """Evaluate deterministic ProofCron invariants against the captured probe snapshot."""
            if state["probe"] is None:
                state["probe"] = probe_endpoint_with_openminion_fetch(target)
            if state["invariants"] is None:
                state["invariants"] = evaluate_invariants(
                    target,
                    state["probe"],
                    pre_run_commitment_sha256=state["commitment"],
                )
            return state["invariants"].model_dump(mode="json")

        @tool
        def seal_signed_receipt() -> dict[str, Any]:
            """Seal and append a hash-chained HMAC-signed ProofCron receipt to the audit ledger."""
            if state["invariants"] is None:
                evaluate_proofcron_invariants()
            inv_report: InvariantReport = state["invariants"]
            if state["receipt"] is None:
                tag = (
                    "healthy"
                    if inv_report.all_passed
                    else ("silent_failure" if inv_report.silent_failure_detected else "failed")
                )
                state["receipt"] = ledger.append(
                    run_id=run_id,
                    snapshot=state["probe"],
                    report=inv_report,
                    verdict_status=tag,
                )
            return state["receipt"].model_dump(mode="json")

        def _approve_handoff(tool_name: str, _args: dict[str, Any], _agent_id: str) -> bool:
            name = str(tool_name or "")
            if "transfer_to_triage" in name:
                state["handoff_approved"] = True
                return True
            return any(
                allowed in name
                for allowed in (
                    "probe_endpoint_http",
                    "evaluate_proofcron_invariants",
                    "seal_signed_receipt",
                )
            )

        monitor_agent = Agent(
            config_path=str(cfg_path),
            agent_id="monitor",
            instructions=(
                "You are the CronProof Monitor Agent. Execute these steps in order:\n"
                "1. Call probe_endpoint_http.\n"
                "2. Call evaluate_proofcron_invariants.\n"
                "3. Call seal_signed_receipt.\n"
                "4. Hand off all evidence to the triage specialist via transfer_to_triage.\n"
                "Do not skip any step."
            ),
            tools=[probe_endpoint_http, evaluate_proofcron_invariants, seal_signed_receipt],
            handoffs=[
                Handoff(
                    target=triage_agent,
                    name="transfer_to_triage",
                    description="Transfer observed probe, invariants, and signed receipt to TriageAgent.",
                )
            ],
        )

        res = monitor_agent.run(
            f"Run scheduled CronProof monitoring for target '{target.name}' ({target.url}) "
            f"under pre-run commitment {state['commitment'][:12]} and hand off to triage.",
            approval_callback=_approve_handoff,
        )

        # Ensure deterministic evidence was captured even if a live LLM skipped a tool
        if state["probe"] is None:
            state["probe"] = probe_endpoint_with_openminion_fetch(target)
        if state["invariants"] is None:
            state["invariants"] = evaluate_invariants(
                target,
                state["probe"],
                pre_run_commitment_sha256=state["commitment"],
            )
        if state["receipt"] is None:
            inv_report = state["invariants"]
            tag = (
                "healthy"
                if inv_report.all_passed
                else ("silent_failure" if inv_report.silent_failure_detected else "failed")
            )
            state["receipt"] = ledger.append(
                run_id=run_id,
                snapshot=state["probe"],
                report=inv_report,
                verdict_status=tag,
            )

        verdict = _extract_verdict(res)
        tools_used = list(getattr(res, "tools_used", []) or [])
        handoff_occurred = bool(
            state["handoff_approved"]
            or any("transfer_to_triage" in t for t in tools_used)
        )
        return (
            state["probe"],
            state["invariants"],
            state["receipt"],
            verdict,
            tools_used,
            handoff_occurred,
        )


def run_scheduled_monitor(
    *,
    target: ProbeTarget,
    provider_mode: str = "mock",
    scenario: str = "custom",
    model: str | None = None,
    base_url: str | None = None,
    ledger_path: str | Path = "cronproof_ledger.jsonl",
    signing_key: str | None = None,
    retry_transient_in_scheduler: bool = True,
    max_attempts: int = 3,
    live_triage_only: bool | None = None,
) -> CronProofRunOutcome:
    """Execute a complete scheduled monitoring cycle via OpenMinion's real CronScheduler."""
    started = time.monotonic()
    run_id = f"cprun_{uuid4().hex[:10]}"
    scheduled_at_utc = datetime.now(timezone.utc).isoformat()
    ledger = ReceiptLedger(ledger_path, signing_key=signing_key)

    mock_ctx = LocalDeterministicOpenAIServer() if provider_mode.strip().lower() == "mock" else None
    outcome_box: dict[str, Any] = {}
    error_box: dict[str, BaseException] = {}
    terminal_event = threading.Event()
    attempt_counter = {"count": 0}

    try:
        mock_base_url: str | None = None
        if mock_ctx is not None:
            mock_ctx.__enter__()
            mock_base_url = mock_ctx.base_url

        spec = build_provider_spec(
            mode=provider_mode,
            model=model,
            base_url=base_url,
            mock_base_url=mock_base_url,
        )
        if live_triage_only is not None:
            spec.live_triage_only = bool(live_triage_only)

        with TemporaryDirectory(prefix="cronproof_cron_") as cron_tmp:
            db_path = Path(cron_tmp) / "cronproof_scheduler.db"
            repository = create_sqlite_cron_repository(db_path=db_path)
            manager = TaskManager.from_cron_repository(repository)
            due_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            record = manager.schedule_task(
                name=f"cronproof:{target.name}",
                schedule={"kind": "at", "at": due_at.isoformat()},
                payload={
                    "kind": "agentTurn",
                    "message": f"Probe {target.url}",
                },
                agent_id="monitor",
                max_attempts=max_attempts,
            )

            def _execute_turn(_job: dict[str, Any], run_meta: dict[str, Any]) -> CronExecutionResult:
                attempt_counter["count"] += 1
                attempts_now = int(run_meta.get("attempts") or attempt_counter["count"])

                try:
                    # First do a fast pre-check when retry_transient_in_scheduler is enabled so transient
                    # 429s trigger a clean typed CronError(retryable=True) without wasting LLM tokens
                    # and without hitting OpenMinion bug #1027!
                    precomputed: tuple[ProbeSnapshot, InvariantReport, SignedReceipt] | None = None
                    if retry_transient_in_scheduler:
                        commitment = compute_pre_run_commitment(
                            target, run_id=run_id, scheduled_at_utc=scheduled_at_utc
                        )
                        snap = probe_endpoint_with_openminion_fetch(target)
                        inv = evaluate_invariants(
                            target, snap, pre_run_commitment_sha256=commitment
                        )
                        if inv.retryable and attempts_now < max_attempts:
                            raise CronError(
                                "upstream_transient_error",
                                f"Transient retryable HTTP {snap.get_status} on {target.url} "
                                f"(attempt {attempts_now}/{max_attempts})",
                                retryable=True,
                            )
                        verdict_tag = (
                            "healthy"
                            if inv.all_passed
                            else ("silent_failure" if inv.silent_failure_detected else "failed")
                        )
                        rcpt = ledger.append(
                            run_id=run_id,
                            snapshot=snap,
                            report=inv,
                            verdict_status=verdict_tag,
                        )
                        precomputed = (snap, inv, rcpt)

                    (
                        probe,
                        invariants,
                        receipt,
                        verdict,
                        tools_used,
                        handoff_occurred,
                    ) = _run_multi_agent_triage(
                        spec=spec,
                        target=target,
                        run_id=run_id,
                        scheduled_at_utc=scheduled_at_utc,
                        ledger=ledger,
                        precomputed=precomputed,
                    )
                except CronError:
                    raise
                except BaseException as exc:  # noqa: BLE001
                    error_box["exc"] = exc
                    raise

                grounding = audit_handoff_grounding(
                    probe=probe,
                    invariants=invariants,
                    receipt=receipt,
                    verdict=verdict,
                )
                outcome_box["data"] = {
                    "probe": probe,
                    "invariants": invariants,
                    "receipt": receipt,
                    "verdict": verdict,
                    "grounding": grounding,
                    "tools_used": tools_used,
                    "handoff_occurred": handoff_occurred,
                }
                return CronExecutionResult(
                    summary=verdict.handoff_summary,
                    output={
                        "verdict_status": verdict.status,
                        "receipt_hash": receipt.receipt_hash,
                        "grounding_passed": grounding.passed,
                    },
                )

            def _on_event(event_name: str, payload: dict[str, Any]) -> None:
                if (
                    event_name == "cron.run.finished"
                    and payload.get("job_id") == record.cron_job_id
                    and payload.get("state") in {"finished", "succeeded", "failed", "cancelled", "timed_out"}
                ):
                    terminal_event.set()

            scheduler = CronScheduler(
                store=repository,
                daemon_id=f"cronproof-{run_id}",
                tick_seconds=0.05,
                lease_ttl_seconds=30,
                max_concurrent_runs=1,
                execute_agent_turn=_execute_turn,
                record_task_outcomes=manager.reconcile_scheduled_outcomes,
                on_event=_on_event,
            )
            scheduler.start()
            try:
                finished = terminal_event.wait(timeout=60.0)
            finally:
                scheduler.shutdown(grace_s=2.0)

            runs = manager.list_scheduled_runs(job_id=record.cron_job_id)
            run_state = str(runs[0]["state"]) if runs else "unknown"
            run_attempts = int(runs[0]["attempts"]) if runs else attempt_counter["count"]

            if "exc" in error_box:
                raise error_box["exc"]
            if not finished or "data" not in outcome_box:
                raise RuntimeError(
                    f"CronScheduler run did not finish within timeout (state={run_state})"
                )

            data = outcome_box["data"]
            elapsed_ms = int((time.monotonic() - started) * 1000)
            return CronProofRunOutcome(
                run_id=run_id,
                provider_mode=spec.mode,
                model=spec.model,
                scenario=scenario,
                scheduler_run_state=run_state,
                scheduler_attempts=run_attempts,
                probe=data["probe"],
                invariants=data["invariants"],
                receipt=data["receipt"],
                verdict=data["verdict"],
                grounding_audit=data["grounding"],
                tools_used=data["tools_used"],
                handoff_occurred=data["handoff_occurred"],
                elapsed_ms=elapsed_ms,
            )
    finally:
        if mock_ctx is not None:
            mock_ctx.__exit__(None, None, None)

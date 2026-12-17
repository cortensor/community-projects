"""Surface 2: structured AI doctor workflow built on the OpenMinion Agent SDK."""

from __future__ import annotations

import functools
import json
import logging
import re
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any

import openminion.api as om
from openminion.tools import tool
from pydantic import ValidationError

from minion_xray.models import DiagnosisReport, TraceRunDetail, WSEvent, WSEventType
from minion_xray.runtime.approval_hub import ApprovalHub, ApprovalRequestPayload, utc_now_iso
from minion_xray.runtime.config_bridge import ManagedConfigBridge, ManagedRunConfig, SettingsStore
from minion_xray.storage.db import TraceStore

logger = logging.getLogger(__name__)
DOCTOR_AGENT_NAME = "minion_doctor"
_FENCED_BLOCK_RE = re.compile(r"```(?:json)?\s*(.*?)```", re.DOTALL | re.IGNORECASE)
_READONLY_HANDOFF_TOOLS = frozenset({"transfer_to_cache_auditor", "transfer_to_tool_auditor"})
_MAIN = "You are Minion X-Ray Doctor, a prompt-cache and context-efficiency auditor. Inspect the trace with the read-only tools, delegate cache analysis to cache_auditor and tool-output bloat or loop analysis to tool_auditor, then synthesize root causes and actionable recommendations from the evidence. Call export_optimization_patch only when the user explicitly asks for a patch export."  # noqa: E501
_CACHE_P = "You are cache_auditor. Call get_trace_overview and get_cache_bust_details once, then immediately reply with a concise 3-5 bullet summary of hit ratio, cache-bust call indices, divergence sections, and wasted tokens."  # noqa: E501
_TOOL_P = "You are tool_auditor. Call get_bloat_and_loop_evidence and get_trace_overview once, then immediately reply with a concise 3-5 bullet summary of findings, largest context segments, and any bloat or loop thrashing."  # noqa: E501


class DoctorWorkflowError(RuntimeError):
    """Raised when a diagnosis run fails with a stable diagnostic code."""

    def __init__(self, error_code: str, message: str) -> None:
        super().__init__(f"{error_code}: {message}")
        self.error_code, self.diagnostic_message = error_code, message


def _extract_report_from_text(raw_text: str, run_id: str) -> DiagnosisReport | None:
    """Recover a DiagnosisReport from fenced JSON blocks or embedded objects."""
    candidates = [m.group(1).strip() for m in _FENCED_BLOCK_RE.finditer(raw_text)]
    decoder, cursor = json.JSONDecoder(), 0
    while (start := raw_text.find("{", cursor)) >= 0:
        try:
            _, end = decoder.raw_decode(raw_text[start:])
            candidates.append(raw_text[start : start + end])
            cursor = start + end
        except json.JSONDecodeError:
            cursor = start + 1
    for candidate in candidates:
        try:
            report = DiagnosisReport.model_validate_json(candidate)
            return report.model_copy(update={"run_id": run_id})
        except ValidationError:
            continue
    return None


def _bind_tool(method: Callable[..., str], **opts: Any) -> Callable[..., Any]:
    return tool(**opts)(functools.wraps(method)(lambda *args, **kwargs: method(*args, **kwargs)))


class DoctorWorkflow:
    """Run AI diagnosis sessions and persist structured DiagnosisReports."""

    def __init__(
        self,
        *,
        store: TraceStore,
        settings_store: SettingsStore,
        config_bridge: ManagedConfigBridge,
        approval_hub: ApprovalHub,
        emit_event: Callable[[WSEvent], None] | None = None,
        provider_override: str | None = None,
        agent_factory: Callable[..., tuple[Any, Any]] | None = None,
    ) -> None:
        self.store, self.settings_store, self.config_bridge = store, settings_store, config_bridge
        self.approval_hub, self._emit_event = approval_hub, emit_event
        self.provider_override, self._agent_factory = provider_override, agent_factory
        self._lock, self._threads = threading.RLock(), []

    def _emit(self, event_type: WSEventType, run_id: str, payload: dict[str, object]) -> None:
        if self._emit_event is None:
            return
        try:
            event = WSEvent(type=event_type, ts=utc_now_iso(), run_id=run_id, payload=payload)
            self._emit_event(event)
        except Exception:  # noqa: BLE001 - UI callback failure must not kill diagnosis
            logger.warning("Failed to emit %s event", event_type, exc_info=True)

    def get_trace_overview(self, run_id: str) -> str:
        """Return aggregate metrics and a per-call token/cache/cost summary."""
        detail = self.store.get_run_detail(run_id)
        if detail is None:
            return f"Run: {run_id}\nNo trace data was found for this run_id."
        totals = f"Totals: calls={detail.call_count} in={detail.input_tokens} out={detail.output_tokens} cached={detail.cached_input_tokens} hit={detail.cache_hit_ratio:.3f} cost={detail.total_estimated_cost_usd:.6f} findings={detail.finding_count} health={detail.health_score}"  # noqa: E501
        lines = [f"Run: {detail.run_id} title={detail.title!r} status={detail.status}", totals]
        lines.extend(
            f"- call#{c.call_index} model={c.model} in={c.input_tokens} out={c.output_tokens} cached={c.cached_input_tokens} hit={c.cache_hit_ratio:.3f} cost={c.estimated_cost_usd:.6f} latency_ms={c.latency_ms} cache_bust={c.cache_diff is not None}"
            for c in detail.calls
        )  # noqa: E501
        return "\n".join(lines)

    def get_cache_bust_details(self, run_id: str) -> str:
        """Return cache-bust divergence details and the diverging snippets."""
        detail = self.store.get_run_detail(run_id)
        if detail is None:
            return f"Run: {run_id}\nNo trace data was found for this run_id."
        busts = [c for c in detail.calls if c.cache_diff is not None]
        if not busts:
            return f"No cache-bust events detected for run {run_id}."
        lines = [f"Cache-bust events for run {run_id} ({len(busts)}):"]
        for c in busts:
            if (diff := c.cache_diff) is not None:
                row = f"- call#{c.call_index} prev_call#{diff.prev_call_index} prev_hit={diff.prev_cache_hit_ratio:.3f} curr_hit={diff.curr_cache_hit_ratio:.3f} lcp={diff.lcp_char_offset} section={diff.divergence_section!r} wasted={diff.estimated_wasted_tokens}\n  prev_snippet: {diff.prev_snippet}\n  curr_snippet: {diff.curr_snippet}"  # noqa: E501
                lines.append(row)
        return "\n".join(lines)

    def get_bloat_and_loop_evidence(self, run_id: str) -> str:
        """Return HealthFinding evidence plus the largest context segments."""
        detail = self.store.get_run_detail(run_id)
        if detail is None:
            return f"Run: {run_id}\nNo trace data was found for this run_id."
        lines = [f"Health findings for run {run_id} ({len(detail.findings)}):"]
        if not detail.findings:
            lines.append("- none")
        for f in detail.findings:
            finding_row = f"- {f.code} severity={f.severity} call#{f.call_index} title={f.title!r} wasted_tokens={f.wasted_tokens} summary={f.summary}"  # noqa: E501
            lines.append(finding_row)
            if f.evidence:
                lines.append(f"  evidence: {json.dumps(f.evidence, default=str)[:300]}")
        segments = [(c.call_index, s) for c in detail.calls for s in c.segments]
        segments.sort(key=lambda item: item[1].estimated_tokens, reverse=True)
        lines.append("Top segments by estimated_tokens:")
        lines.extend(
            f"- call#{idx} kind={s.kind} label={s.label!r} tokens={s.estimated_tokens} share={s.share_ratio:.3f} chars={s.chars} preview={s.preview[:120]!r}"
            for idx, s in segments[:8]
        )  # noqa: E501
        if not segments:
            lines.append("- none")
        return "\n".join(lines)

    def export_optimization_patch(self, run_id: str, filename: str, content: str) -> str:
        """Write an optimization patch under the workspace's managed patch folder."""
        del run_id
        raw_name = str(filename or "").strip()
        normalized = raw_name.replace("\\", "/")
        relative = Path(normalized)
        bad = not raw_name or "\x00" in raw_name or normalized.startswith("/")
        bad = bad or bool(re.match(r"^[A-Za-z]:", normalized))
        bad = bad or any(part in {"", ".", ".."} for part in relative.parts)
        if bad:
            raise ValueError(f"Patch filename is not allowed: {filename!r}")
        workspace = Path(self.settings_store.get_settings().workspace_dir)
        export_root = workspace.expanduser().resolve() / ".minion-xray-patches"
        resolved = (export_root / relative).resolve()
        if not resolved.is_relative_to(export_root) or resolved == export_root:
            raise ValueError(f"Patch path escapes the export root: {filename!r}")
        resolved.parent.mkdir(parents=True, exist_ok=True)
        resolved.write_text(content, encoding="utf-8")
        return f"Exported optimization patch to {resolved}"

    def build_tools(self) -> list[Callable[..., Any]]:
        """Build the three read-only tools and the approval-gated export tool."""
        read_only: dict[str, Any] = {"min_scope": "READ_ONLY", "idempotent": True}
        return [
            _bind_tool(self.get_trace_overview, **read_only),
            _bind_tool(self.get_cache_bust_details, **read_only),
            _bind_tool(self.get_bloat_and_loop_evidence, **read_only),
            _bind_tool(self.export_optimization_patch),
        ]

    def make_approval_callback(self, run_id: str) -> Callable[[str, dict[str, Any], str], bool]:
        """Return an approval callback bridging OpenMinion to ApprovalHub (source=doctor)."""

        def approval_callback(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
            if tool_name in _READONLY_HANDOFF_TOOLS:
                return True
            preview = json.dumps(args, ensure_ascii=False, default=str)[:197]
            risk = f"Doctor agent requests write tool '{tool_name}': {preview}"
            payload = ApprovalRequestPayload(
                approval_id, run_id, f"doctor-{run_id}", "doctor", tool_name, dict(args), risk
            )
            return self.approval_hub.request_approval(payload) == "allow_once"

        return approval_callback

    def _create_agent(
        self,
        cfg: ManagedRunConfig,
        tools: list[Callable[..., Any]],
        approval_callback: Callable[[str, dict[str, Any], str], bool],
    ) -> tuple[om.Agent[Any, DiagnosisReport], om.APIRuntime]:
        runtime = om.APIRuntime.from_config_path(
            str(cfg.config_path),
            home_root=str(cfg.home_dir),
            data_root=str(cfg.data_root),
            logging_mode="interactive",
        )
        try:
            ro = {str(t.tool_decl.name) for t in tools if t.tool_decl.min_scope == "READ_ONLY"}
            c_tools = sorted(ro & {"get_trace_overview", "get_cache_bust_details"})
            t_tools = sorted(ro & {"get_bloat_and_loop_evidence", "get_trace_overview"})
            seed = om.Agent(runtime=runtime, name=DOCTOR_AGENT_NAME, instructions=_MAIN)
            kw: dict[str, Any] = {"timeout_seconds": 90}
            c_ag = om.subagent(
                seed, instructions=_CACHE_P, tools=c_tools, name="cache_auditor", **kw
            )
            t_ag = om.subagent(seed, instructions=_TOOL_P, tools=t_tools, name="tool_auditor", **kw)
            handoffs = [
                om.Handoff(c_ag, description="Audit cache hit ratio and cache busts."),
                om.Handoff(t_ag, description="Audit tool bloat and loop thrashing."),
            ]
            agent: om.Agent[Any, DiagnosisReport] = om.Agent(
                runtime=runtime,
                instructions=_MAIN,
                output_type=DiagnosisReport,
                tools=tools,
                handoffs=handoffs,
                name=DOCTOR_AGENT_NAME,
            )
            return agent, runtime
        except BaseException:
            runtime.close()
            raise

    def _prompt(self, run_id: str, detail: TraceRunDetail, export_patch: bool) -> str:
        export_line = "Then export a patch." if export_patch else "No patch export."
        schema = "Return a single JSON object matching the DiagnosisReport schema: run_id, health_score (0-100), executive_summary, root_causes[{category, call_index, explanation, impact_tokens}], recommendations[{priority (1-5), title, concrete_change, expected_token_saving_pct}], cache_audit_summary, tool_audit_summary."  # noqa: E501
        return f"Diagnose trace run {run_id}. Metrics: calls={detail.call_count} input_tokens={detail.input_tokens} cached={detail.cached_input_tokens} cache_hit={detail.cache_hit_ratio:.3f} findings={detail.finding_count} health={detail.health_score}. Use the read-only tools and delegate to cache_auditor and tool_auditor. Final answer format: {schema} {export_line}"  # noqa: E501

    def _coerce_report(self, output: Any, text: str, run_id: str) -> DiagnosisReport:
        if isinstance(output, DiagnosisReport):
            return output.model_copy(update={"run_id": run_id})
        if isinstance(output, dict):
            return DiagnosisReport.model_validate({**output, "run_id": run_id})
        raw = output if isinstance(output, str) and output.strip() else text
        recovered = _extract_report_from_text(raw, run_id)
        if recovered is None:
            raise ValueError("Invalid DiagnosisReport JSON output")
        return recovered

    @staticmethod
    def _close_runtime(runtime: Any, run_id: str) -> None:
        if runtime is None:
            return
        try:
            runtime.close()
        except Exception:  # noqa: BLE001 - close failures are logged, not fatal
            logger.warning("Failed to close doctor runtime for %s", run_id, exc_info=True)

    def _fail(self, run_id: str, error_code: str, message: str, *, touch_store: bool) -> None:
        if touch_store and self.store.run_exists(run_id):
            self.store.set_diagnosis_status(run_id, "failed")
        payload = {"error_code": error_code, "message": message}
        self._emit(WSEventType.DOCTOR_FAILED, run_id, payload)
        raise DoctorWorkflowError(error_code, message)

    def _complete(
        self, report: DiagnosisReport, run_id: str, session_id: str | None, om_run_id: str | None
    ) -> DiagnosisReport:
        upd = {
            "run_id": run_id,
            "openminion_session_id": session_id or report.openminion_session_id,
            "openminion_run_id": om_run_id or report.openminion_run_id,
        }
        finalized = report.model_copy(update=upd)
        self.store.save_diagnosis(finalized)
        self._emit(WSEventType.DOCTOR_COMPLETED, run_id, finalized.model_dump(mode="json"))
        return finalized

    def diagnose_run(
        self,
        run_id: str,
        *,
        export_patch: bool = False,
        resume_session_id: str | None = None,
        follow_up: str | None = None,
    ) -> DiagnosisReport:
        """Run the doctor agent for ``run_id`` and persist the structured report."""
        if not self.store.run_exists(run_id):
            self._fail(run_id, "RUN_NOT_FOUND", f"Unknown run_id: {run_id}", touch_store=False)
        self.store.set_diagnosis_status(run_id, "running")
        detail = self.store.get_run_detail(run_id)
        if detail is None:
            self._fail(run_id, "RUN_NOT_FOUND", f"Unknown run_id: {run_id}", touch_store=True)
        prior = detail.latest_diagnosis.openminion_session_id if detail.latest_diagnosis else None
        session_id = resume_session_id or (prior if follow_up else None)
        msg = follow_up or self._prompt(run_id, detail, export_patch)
        runtime: Any = None
        try:
            cfg = self.config_bridge.write_run_config(
                f"doctor-{run_id}",
                self.settings_store.get_settings(),
                provider_override=self.provider_override,
            )
            tools, cb = self.build_tools(), self.make_approval_callback(run_id)
            agent, runtime = (self._agent_factory or self._create_agent)(cfg, tools, cb)
            run_kw: dict[str, Any] = {
                "session_id": session_id,
                "resume": bool(session_id),
                "approval_callback": cb,
                "timeout_seconds": 240.0,
            }
            result = agent.run(msg, **run_kw)
            report = self._coerce_report(result.output, result.text, run_id)
            eff_sid = getattr(result, "session_id", None) or session_id
            return self._complete(report, run_id, eff_sid, getattr(result, "run_id", None))
        except DoctorWorkflowError:
            raise
        except om.AgentOutputValidationError as exc:
            recovered = _extract_report_from_text(exc.raw_text, run_id)
            if recovered is not None:
                return self._complete(recovered, run_id, session_id, None)
            self._fail(run_id, "OUTPUT_VALIDATION_ERROR", str(exc), touch_store=True)
        except om.ProviderError as exc:
            self._fail(run_id, "PROVIDER_ERROR", str(exc), touch_store=True)
        except om.TurnTimeoutError as exc:
            self._fail(run_id, "TURN_TIMEOUT", str(exc), touch_store=True)
        except Exception as exc:  # noqa: BLE001 - mapped to DOCTOR_FAILED event
            logger.exception("Doctor diagnosis failed for %s", run_id)
            self._fail(run_id, "DOCTOR_ERROR", f"{type(exc).__name__}: {exc}", touch_store=True)
        finally:
            self._close_runtime(runtime, run_id)
        raise DoctorWorkflowError("DOCTOR_ERROR", "unreachable diagnosis state")

    def start_diagnosis_async(self, run_id: str, *, export_patch: bool = False) -> None:
        """Launch a diagnosis in a daemon thread for REST endpoint callers."""

        def _worker() -> None:
            try:
                self.diagnose_run(run_id, export_patch=export_patch)
            except DoctorWorkflowError as exc:
                logger.info("Background doctor diagnosis failed: %s", exc)
            except Exception:  # noqa: BLE001 - background worker must not crash
                logger.exception("Unexpected background doctor failure for %s", run_id)

        thread = threading.Thread(target=_worker, name=f"minion-xray-doctor-{run_id}", daemon=True)
        with self._lock:
            self._threads = [item for item in self._threads if item.is_alive()] + [thread]
        thread.start()

    def shutdown(self, timeout_s: float = 5.0) -> None:
        """Wait briefly for active background diagnosis threads to finish."""
        with self._lock:
            threads = list(self._threads)
        for thread in threads:
            if thread.is_alive():
                thread.join(timeout=timeout_s)

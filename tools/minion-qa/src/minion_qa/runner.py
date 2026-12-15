"""Agent and APIRuntime execution surfaces for MinionQA."""

from __future__ import annotations

from contextlib import ExitStack
import json
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from pydantic import ValidationError

from openminion import (
    Agent,
    AgentOutputValidationError,
    ProviderError,
    TurnTimeoutError,
    tool,
)
from openminion.api import APIRuntime

from .checks import (
    compare_with_previous_qa_run,
    inspect_project_manifest,
    is_github_repo_target,
    probe_provider_config,
    run_bounded_qa_checks,
    scan_secret_hygiene,
)
from .ledger import QALedger
from .schemas import QAReport
from .tools import qa_execute_tests


@dataclass
class AuditExecutionOutcome:
    request_id: str
    runtime_mode: str
    report: QAReport | None
    raw_text: str
    session_id: str | None = None
    trace_id: str | None = None
    run_id: str | None = None
    approvals_seen: list[dict[str, Any]] = field(default_factory=list)
    stream_events: list[str] = field(default_factory=list)
    sdk_notes: list[str] = field(default_factory=list)
    error: str | None = None


def _normalize_target(target: str) -> str:
    gh = is_github_repo_target(target)
    if gh:
        return gh
    return str(Path(target).expanduser().resolve())


def _extract_report_from_text(raw_text: str) -> tuple[QAReport | None, str | None]:
    """Extract QAReport JSON even when wrapped in prose or leaked fallback envelope."""
    text = raw_text.strip()
    if re.match(r"^[A-Za-z0-9_.-]+:\s*", text):
        prefix_removed = text.split(":", 1)[1].strip()
        if "{" in prefix_removed:
            text = prefix_removed

    try:
        obj = json.loads(text)
        if isinstance(obj, dict):
            if obj.get("name") == "respond" and isinstance(obj.get("parameters"), dict):
                ans = obj["parameters"].get("answer")
                if isinstance(ans, str):
                    text = ans
            elif isinstance(obj.get("tool_calls"), list) and obj["tool_calls"]:
                first = obj["tool_calls"][0]
                if isinstance(first, dict) and first.get("name") == "respond":
                    args = first.get("arguments") or first.get("parameters") or {}
                    if isinstance(args, dict) and isinstance(args.get("answer"), str):
                        text = args["answer"]
    except Exception:
        pass

    match = re.search(r"\{[\s\S]*\}", text)
    if not match:
        return None, "No JSON object found in model reply."
    try:
        return QAReport.model_validate_json(match.group(0)), None
    except ValidationError as exc:
        return None, f"JSON failed QAReport validation: {exc}"


def build_deterministic_report(
    target: str,
    *,
    config_path: str | None = None,
    run_tests: bool = False,
    ledger_path: str = ".minion_qa_state/ledger.db",
) -> QAReport:
    """Deterministic baseline scoring using the same inspection primitives as @tool."""
    norm_target = _normalize_target(target)
    manifest = inspect_project_manifest(norm_target)
    secrets = scan_secret_hygiene(norm_target)
    provider = probe_provider_config(config_path)
    history = compare_with_previous_qa_run(norm_target, db_path=ledger_path)
    test_res = run_bounded_qa_checks(norm_target) if run_tests else None

    blockers: list[str] = []
    warnings: list[str] = []
    passed: list[str] = []
    next_actions: list[str] = []
    score = 100

    if not manifest.get("ok"):
        blockers.append(str(manifest.get("error") or "Manifest inspection failed"))
        score -= 50
    else:
        for key, label, penalty, is_blocker in [
            ("has_readme", "README.md present", 15, True),
            ("has_license", "LICENSE present", 15, True),
            ("has_packaging", "Packaging manifest present", 10, True),
            ("has_env_example", ".env.example present", 5, False),
            ("has_cortensor_meta", "Cortensor PROJECTS.yml/STATUS.md/RELEASE.md present", 10, False),
        ]:
            if manifest.get(key):
                passed.append(label)
            else:
                score -= penalty
                if is_blocker:
                    blockers.append(f"Missing required artifact: {label}")
                else:
                    warnings.append(f"Missing recommended artifact: {label}")
                    next_actions.append(f"Add {label}")
        if manifest.get("test_file_count", 0) > 0:
            passed.append(f"Found {manifest['test_file_count']} test file(s)")
        elif manifest.get("mode") == "local":
            score -= 10
            warnings.append("No test files found")
            next_actions.append("Add unit/smoke tests under tests/")

    for finding in secrets.get("findings", []):
        if finding.get("severity") == "critical":
            blockers.append(f"{finding.get('file')}: {finding.get('detail')}")
            score -= 25
        else:
            warnings.append(f"{finding.get('file')}: {finding.get('detail')}")
            score -= 5

    if not any(f.get("severity") == "critical" for f in secrets.get("findings", [])):
        passed.append("Secret hygiene scan clean (no hardcoded keys)")

    if provider.reachable:
        passed.append(f"Provider reachable ({provider.provider}/{provider.model})")
    else:
        warnings.append(f"Provider probe unreachable: {provider.detail}")

    if test_res is not None:
        if test_res.get("ok"):
            passed.append("Bounded compileall/test checks passed")
        else:
            blockers.append("Bounded test execution failed")
            score -= 25

    score = max(0, min(100, score))
    verdict = "FAIL" if blockers else ("HOLD" if score < 80 else "SHIP")
    if history.get("has_previous"):
        prev_score = int(history.get("previous_score", score))
        delta = score - prev_score
        reg_delta = f"{delta:+d} points vs {history.get('previous_verdict')} ({prev_score}/100)"
    else:
        reg_delta = "no_prior_run"

    return QAReport(
        target=norm_target,
        verdict=verdict,
        score=score,
        summary=f"Audit of {norm_target}: {verdict} ({score}/100).",
        blockers=blockers,
        warnings=warnings,
        passed_checks=passed,
        regression_delta=reg_delta,
        next_actions=next_actions or ["Ready for submission/release."],
    )


def _make_evidence_tool(
    *,
    config_path: str | None,
    ledger_path: str,
    captured: dict[str, QAReport],
) -> Callable[[str], dict[str, Any]]:
    @tool(min_scope="READ_ONLY", idempotent=True)
    def qa_collect_evidence(target: str) -> dict[str, Any]:
        """Collect manifest, secret hygiene, provider probe, history, and draft QAReport."""
        draft = build_deterministic_report(
            target,
            config_path=config_path,
            run_tests=False,
            ledger_path=ledger_path,
        )
        captured["draft"] = draft
        return {
            "observed_at": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()),
            "report_draft": draft.model_dump(),
        }

    return qa_collect_evidence


def _build_prompt(target: str, run_tests: bool) -> str:
    if run_tests:
        return (
            f"Audit '{target}' using qa_collect_evidence and also run qa_execute_tests on '{target}'. "
            "Provide a concise 1-sentence summary followed by the final QAReport JSON object "
            "and incorporate the test pass/fail results into the QAReport JSON object."
        )
    return (
        f"Audit '{target}' using qa_collect_evidence. "
        "Provide a concise 1-sentence summary followed by the exact report_draft JSON object."
    )


def run_agent_audit(
    target: str,
    *,
    agent_id: str | None = None,
    config_path: str | None = None,
    session_id: str | None = None,
    run_tests: bool = False,
    approve_exec: bool = False,
    timeout_seconds: float = 120.0,
    ledger_path: str = ".minion_qa_state/ledger.db",
    on_delta: Callable[[Any], None] | None = None,
) -> AuditExecutionOutcome:
    """Execute QA audit using the high-level openminion.Agent SDK surface."""
    norm_target = _normalize_target(target)
    request_id = f"qa-{uuid.uuid4().hex[:12]}"
    effective_session = session_id or f"minion-qa-{uuid.uuid4().hex[:8]}"
    approvals_seen: list[dict[str, Any]] = []
    sdk_notes: list[str] = []
    captured: dict[str, QAReport] = {}

    evidence_tool = _make_evidence_tool(
        config_path=config_path,
        ledger_path=ledger_path,
        captured=captured,
    )
    tools: list[Any] = [evidence_tool]
    forced = ["qa_collect_evidence"]
    if run_tests:
        tools.append(qa_execute_tests)

    def _approval_cb(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        approvals_seen.append(
            {
                "approval_id": approval_id,
                "tool_name": tool_name,
                "args": args,
                "decision": approve_exec,
            }
        )
        return bool(approve_exec and tool_name == "qa_execute_tests")

    try:
        with Agent(
            agent_id=agent_id,
            config_path=config_path,
            tools=tools,
            forced_tools=forced,
            session_id=effective_session,
            output_type=QAReport,
        ) as agent:
            prompt = _build_prompt(norm_target, run_tests)
            if on_delta is not None:
                res = agent.run_stream(
                    prompt,
                    on_delta=on_delta,
                    timeout_seconds=timeout_seconds,
                    approval_callback=_approval_cb if run_tests else None,
                )
            else:
                res = agent.run(
                    prompt,
                    timeout_seconds=timeout_seconds,
                    approval_callback=_approval_cb if run_tests else None,
                )
            report = res.output
            QALedger(ledger_path).record_run(
                request_id=request_id,
                target=norm_target,
                verdict=report.verdict,
                score=report.score,
                summary=report.summary,
                blockers=report.blockers,
                report_payload=report.model_dump(),
                openminion_session_id=res.session_id,
                openminion_trace_id=res.id,
                openminion_run_id=res.run_id,
            )
            return AuditExecutionOutcome(
                request_id=request_id,
                runtime_mode="agent",
                report=report,
                raw_text=res.text,
                session_id=res.session_id,
                trace_id=res.id,
                run_id=res.run_id,
                approvals_seen=approvals_seen,
                sdk_notes=sdk_notes,
            )
    except AgentOutputValidationError as exc:
        if "could not safely update the task conditions" in exc.raw_text.lower() and session_id is None:
            sdk_notes.append("Retried once after transient OpenMinion entry task_context_update clarify.")
            retry = run_agent_audit(
                target,
                agent_id=agent_id,
                config_path=config_path,
                session_id=f"minion-qa-retry-{uuid.uuid4().hex[:8]}",
                run_tests=run_tests,
                approve_exec=approve_exec,
                timeout_seconds=timeout_seconds,
                ledger_path=ledger_path,
                on_delta=on_delta,
            )
            retry.sdk_notes = sdk_notes + retry.sdk_notes
            return retry
        sdk_notes.append(
            "Agent(output_type=QAReport) raised AgentOutputValidationError; attempting envelope recovery."
        )
        recovered, err = _extract_report_from_text(exc.raw_text)
        if recovered is None and "draft" in captured:
            recovered = captured["draft"]
            sdk_notes.append("Recovered QAReport from captured tool evidence draft.")
        if recovered is not None:
            QALedger(ledger_path).record_run(
                request_id=request_id,
                target=norm_target,
                verdict=recovered.verdict,
                score=recovered.score,
                summary=recovered.summary,
                blockers=recovered.blockers,
                report_payload=recovered.model_dump(),
                openminion_session_id=effective_session,
            )
            return AuditExecutionOutcome(
                request_id=request_id,
                runtime_mode="agent",
                report=recovered,
                raw_text=exc.raw_text,
                session_id=effective_session,
                approvals_seen=approvals_seen,
                sdk_notes=sdk_notes,
            )
        return AuditExecutionOutcome(
            request_id=request_id,
            runtime_mode="agent",
            report=None,
            raw_text=exc.raw_text,
            session_id=effective_session,
            approvals_seen=approvals_seen,
            sdk_notes=sdk_notes,
            error=err or str(exc),
        )
    except (ProviderError, TurnTimeoutError) as exc:
        return AuditExecutionOutcome(
            request_id=request_id,
            runtime_mode="agent",
            report=None,
            raw_text="",
            session_id=effective_session,
            approvals_seen=approvals_seen,
            sdk_notes=sdk_notes,
            error=f"{type(exc).__name__}: {exc}",
        )


def _register_runtime_tools(
    runtime: APIRuntime,
    tools: list[Any],
    risk_scope: ExitStack,
) -> tuple[list[str], list[str]]:
    """Register @tool functions on APIRuntime using build_registrar without holding registration lock."""
    from openminion.modules.tool.framework import build_registrar

    registry = runtime.tools
    existing_tools = registry.list()
    registered: list[str] = []
    added_profiles: list[str] = []
    active_specs: dict[str, Any] = {}

    for fn in tools:
        family = fn.tool_family_spec()
        build_registrar(family).register(registry)
        for p in family.exposure_profiles:
            added_profiles.append(p.profile_id)
        for decl in family.tools:
            spec = registry.get(decl.name)
            spec.prompt_visible_runtime_name = True
            if decl.name not in existing_tools:
                registered.append(decl.name)
            active_specs[decl.name] = spec

    action_policy = getattr(runtime, "action_policy", None)
    if action_policy is not None and active_specs:
        risk_scope.enter_context(action_policy.temporary_tool_risks(active_specs))
    return registered, added_profiles


def run_api_runtime_audit(
    target: str,
    *,
    agent_id: str | None = None,
    config_path: str | None = None,
    session_id: str | None = None,
    run_tests: bool = False,
    approve_exec: bool = False,
    timeout_seconds: float = 120.0,
    ledger_path: str = ".minion_qa_state/ledger.db",
) -> AuditExecutionOutcome:
    """Execute QA audit using APIRuntime.submit_turn() and typed TurnChunk streaming."""
    norm_target = _normalize_target(target)
    request_id = f"qa-{uuid.uuid4().hex[:12]}"
    effective_session = session_id or f"minion-qa-api-{uuid.uuid4().hex[:8]}"
    approvals_seen: list[dict[str, Any]] = []
    stream_events: list[str] = []
    sdk_notes: list[str] = [
        "Using APIRuntime.from_config_path() with explicit try/finally runtime.close()."
    ]
    captured: dict[str, QAReport] = {}

    cfg_path = config_path or str(Path.cwd() / ".openminion" / "agents.json")
    runtime = APIRuntime.from_config_path(cfg_path, logging_mode="interactive")
    try:
        evidence_tool = _make_evidence_tool(
            config_path=config_path,
            ledger_path=ledger_path,
            captured=captured,
        )
        tools: list[Any] = [evidence_tool]
        if run_tests:
            tools.append(qa_execute_tests)

        registered: list[str] = []
        added_profiles: list[str] = []
        with ExitStack() as risk_scope:
            registered, added_profiles = _register_runtime_tools(
                runtime, tools, risk_scope
            )
            try:
                allowed = [fn.tool_decl.name for fn in tools]
                payload: dict[str, Any] = {
                    "message": _build_prompt(norm_target, run_tests),
                    "session_id": effective_session,
                    "idempotency_key": request_id,
                    "timeout_seconds": timeout_seconds,
                    "allowed_tools": allowed,
                    "forced_tools": ["qa_collect_evidence"],
                }
                if agent_id:
                    payload["agent_id"] = agent_id

                handle = runtime.submit_turn(payload=payload)
                final_text = ""
                for chunk in handle.stream(timeout_s=timeout_seconds):
                    stream_events.append(f"{chunk.kind}#{chunk.sequence}")
                    if chunk.kind == "approval" and chunk.data.get("phase") == "requested":
                        approval_id = str(chunk.data.get("approval_id") or "")
                        tool_name = str(chunk.data.get("tool_name") or "")
                        decision = (
                            "allow_once"
                            if (approve_exec and tool_name == "qa_execute_tests")
                            else "deny"
                        )
                        approvals_seen.append(
                            {
                                "approval_id": approval_id,
                                "tool_name": tool_name,
                                "decision": decision,
                            }
                        )
                        if approval_id:
                            handle.resolve_approval(
                                approval_id=approval_id, decision=decision
                            )
                    elif chunk.kind == "final_text":
                        final_text = str(chunk.data.get("text") or "")

                response = handle.result(timeout_s=10.0)
                if isinstance(response, dict):
                    body = str(response.get("body") or final_text or "")
                    resp_session = response.get("session_id")
                    resp_run_id = response.get("run_id")
                else:
                    body = str(getattr(response, "final_text", "") or final_text or "")
                    meta = getattr(response, "metadata", {}) or {}
                    resp_session = meta.get("session_id") or effective_session
                    resp_run_id = meta.get("run_id")

                report, err = _extract_report_from_text(body)
                if report is None and "draft" in captured:
                    report = captured["draft"]
                    err = None
                    sdk_notes.append("Recovered QAReport from captured tool evidence draft.")

                if report is not None:
                    QALedger(ledger_path).record_run(
                        request_id=request_id,
                        target=norm_target,
                        verdict=report.verdict,
                        score=report.score,
                        summary=report.summary,
                        blockers=report.blockers,
                        report_payload=report.model_dump(),
                        openminion_session_id=resp_session,
                        openminion_trace_id=handle.trace_id,
                        openminion_run_id=resp_run_id,
                    )
                return AuditExecutionOutcome(
                    request_id=request_id,
                    runtime_mode="api_runtime",
                    report=report,
                    raw_text=body,
                    session_id=resp_session,
                    trace_id=handle.trace_id,
                    run_id=resp_run_id,
                    approvals_seen=approvals_seen,
                    stream_events=stream_events,
                    sdk_notes=sdk_notes,
                    error=err,
                )
            finally:
                for name in reversed(registered):
                    try:
                        runtime.tools.unregister(name)
                    except Exception:
                        pass
                if added_profiles:
                    try:
                        runtime.tools.exposure_service.unregister_profiles(
                            added_profiles
                        )
                    except Exception:
                        pass
    except (ProviderError, TurnTimeoutError) as exc:
        return AuditExecutionOutcome(
            request_id=request_id,
            runtime_mode="api_runtime",
            report=None,
            raw_text="",
            session_id=effective_session,
            approvals_seen=approvals_seen,
            stream_events=stream_events,
            sdk_notes=sdk_notes,
            error=f"{type(exc).__name__}: {exc}",
        )
    finally:
        runtime.close()

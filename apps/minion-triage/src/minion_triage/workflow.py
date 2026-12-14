"""Core MinionTriage multi-step workflow powered by OpenMinion 0.1 Python SDK."""

from __future__ import annotations

from contextlib import ExitStack
from dataclasses import dataclass
import json
from pathlib import Path
from threading import Event
import time
from typing import Any, Callable, TypeVar
from uuid import uuid4

from openminion import (
    APIRuntime,
    Agent,
    AgentOutputValidationError,
    Handoff,
    ProviderError,
    TurnTimeoutError,
    __version__ as OPENMINION_VERSION,
    subagent,
)
from openminion.api import TurnChunk, TurnResponse

from .github_ingest import ingest_issue
from .models import (
    ApprovalRecord,
    IssuePayload,
    ReproPlan,
    StageTelemetry,
    TelemetryEnvelope,
    TriageClassification,
    TriageReport,
)
from .replay_server import LocalReplayServer
from .repo_tools import RepoToolSuite, build_repo_tools
from .runtime_config import resolve_provider_spec, write_isolated_agents_config


@dataclass(frozen=True)
class WorkflowOptions:
    """Configuration for one MinionTriage execution."""

    issue_source: str
    repo_root: Path
    output_dir: Path
    provider: str = "auto"
    model: str | None = None
    base_url: str | None = None
    approve_write: bool = False
    timeout_seconds: float = 120.0
    runtime_root: Path | None = None
    github_token: str | None = None
    session_id: str | None = None


class MinionTriageWorkflow:
    """Deterministic multi-stage GitHub Issue Triage Agent built on OpenMinion 0.1.

    OpenMinion 0.1 primitives exercised in one end-to-end run:
    1. ``APIRuntime`` (application-owned runtime lifecycle, isolated roots, diagnostics)
    2. ``Agent`` + ``@tool(min_scope="READ_ONLY", idempotent=True)`` + ``forced_tools``
    3. ``Agent.run_stream(on_delta=...)`` + Pydantic ``output_type=TriageClassification``
    4. ``subagent()`` bounded specialist child with isolated context & ``output_type=ReproPlan``
    5. ``Handoff`` + default ``WRITE_SAFE`` ``@tool`` guarded by ``approval_callback``
    6. ``APIRuntime.submit_turn()`` typed ``TurnChunk`` stream + ``TurnResponse``
    7. Diagnostics & telemetry (``runtime_posture``, ``tool_inventory_report``, stats/metadata)
    """

    def __init__(self, options: WorkflowOptions) -> None:
        self.options = options

    def run(
        self,
        *,
        on_stage: Callable[[str, str], None] | None = None,
        cancel_event: Event | None = None,
    ) -> TriageReport:
        started_total = time.perf_counter()
        notify = on_stage or (lambda _stage, _msg: None)

        notify("ingest", f"Ingesting issue from {self.options.issue_source}")
        issue = ingest_issue(
            self.options.issue_source,
            github_token=self.options.github_token,
        )

        spec = resolve_provider_spec(self.options.provider)
        repo_root = self.options.repo_root.expanduser().resolve()
        if not repo_root.is_dir():
            raise FileNotFoundError(f"Target repository directory not found: {repo_root}")
        output_dir = self.options.output_dir.expanduser().resolve()
        output_dir.mkdir(parents=True, exist_ok=True)
        runtime_root = (
            self.options.runtime_root.expanduser().resolve()
            if self.options.runtime_root is not None
            else (output_dir / ".openminion-runtime").resolve()
        )
        session_id = (
            self.options.session_id
            or f"minion-triage-issue-{issue.number}-{uuid4().hex[:6]}"
        )

        stages: list[StageTelemetry] = []
        approvals: list[ApprovalRecord] = []
        building_blocks: list[str] = []

        with ExitStack() as stack:
            resolved_base_url = self.options.base_url
            api_key_override: str | None = None
            if spec.name == "local-replay":
                replay = stack.enter_context(LocalReplayServer(issue))
                resolved_base_url = replay.base_url
                api_key_override = "local-replay-key"

            config_path, home_root, data_root, resolved_model = (
                write_isolated_agents_config(
                    runtime_root=runtime_root,
                    spec=spec,
                    model=self.options.model,
                    base_url=resolved_base_url,
                    api_key_override=api_key_override,
                )
            )

            notify("bootstrap", f"Bootstrapping OpenMinion {OPENMINION_VERSION} APIRuntime ({spec.name} / {resolved_model})")
            runtime = APIRuntime.from_config_path(
                str(config_path),
                home_root=home_root,
                data_root=data_root,
                logging_mode="interactive",
            )
            stack.callback(runtime.close)
            building_blocks.append("APIRuntime.from_config_path (isolated home/data roots)")

            # Capture real OpenMinion diagnostics snapshot
            posture_summary = _collect_runtime_diagnostics(runtime)
            building_blocks.append("Diagnostics (runtime_posture + tool_inventory_report)")

            # Build workspace-confined @tool functions (READ_ONLY + WRITE_SAFE)
            tools_suite = build_repo_tools(repo_root=repo_root, output_root=output_dir)
            building_blocks.append("@tool(min_scope='READ_ONLY', idempotent=True)")
            building_blocks.append("@tool(default WRITE_SAFE policy-gated)")

            # Stage 1: Primary Triage & Repo Verification Agent (run_stream + structured output)
            notify("classify", "Running Triage Agent (READ_ONLY repo verification + Pydantic classification)")
            t0 = time.perf_counter()
            stream_events_classify: list[object] = []

            classify_agent = Agent(
                name="triage_classifier",
                agent_id=spec.agent_id,
                runtime=runtime,
                session_id=session_id,
                instructions=_classification_instructions(),
                tools=[
                    tools_suite.inspect_repo_tree,
                    tools_suite.verify_file_reference,
                    tools_suite.read_code_excerpt,
                ],
                forced_tools=["verify_file_reference"],
                output_type=TriageClassification,
            )
            def _run_classify_turn() -> Any:
                stream_events_classify.clear()
                return classify_agent.run_stream(
                    _classification_prompt(issue),
                    on_delta=stream_events_classify.append,
                    timeout_seconds=self.options.timeout_seconds,
                    cancel_event=cancel_event,
                )

            classify_result = _call_with_rate_limit_retry(
                _run_classify_turn,
                stage_label="classify",
                notify=notify,
                cancel_event=cancel_event,
            )

            classification = classify_result.output
            stages.append(
                StageTelemetry(
                    stage="classify_and_verify",
                    openminion_primitive="Agent.run_stream + @tool(READ_ONLY) + forced_tools + output_type",
                    session_id=classify_result.session_id,
                    thread_id=classify_result.thread_id,
                    run_id=classify_result.run_id,
                    run_state=classify_result.run_state,
                    duration_ms=int((time.perf_counter() - t0) * 1000),
                    stream_events=len(stream_events_classify),
                    stats=dict(classify_result.stats),
                    metadata=_safe_metadata(classify_result.metadata),
                )
            )
            building_blocks.append("Agent.run_stream(on_delta=...) + forced_tools")
            building_blocks.append("Structured Output (output_type=TriageClassification)")

            # Stage 2: Bounded Specialist Subagent for Reproduction Checklist & Test Stub
            notify("repro", "Running bounded subagent() for reproduction checklist & pytest/vitest stub")
            t1 = time.perf_counter()
            repro_child = subagent(
                classify_agent,
                name="repro_planner",
                instructions=_repro_instructions(),
                tools=[tools_suite.read_code_excerpt],
                output_type=ReproPlan,
                timeout_seconds=int(max(30, min(self.options.timeout_seconds, 180))),
            )
            # Workaround for Upstream Finding #1: OpenMinion 0.1.24 subagent() drops parent.agent_id
            if repro_child.agent_id is None and classify_agent.agent_id is not None:
                repro_child.agent_id = classify_agent.agent_id

            repro_result = _call_with_rate_limit_retry(
                lambda: repro_child.run(
                    _repro_prompt(issue, classification),
                    timeout_seconds=self.options.timeout_seconds,
                    cancel_event=cancel_event,
                ),
                stage_label="repro",
                notify=notify,
                cancel_event=cancel_event,
            )
            repro_plan = repro_result.output
            stages.append(
                StageTelemetry(
                    stage="repro_and_test_stub",
                    openminion_primitive="subagent() bounded context + output_type=ReproPlan",
                    session_id=repro_result.session_id,
                    thread_id=repro_result.thread_id,
                    run_id=repro_result.run_id,
                    run_state=repro_result.run_state,
                    duration_ms=int((time.perf_counter() - t1) * 1000),
                    stats=dict(repro_result.stats),
                    metadata=_safe_metadata(repro_result.metadata),
                )
            )
            building_blocks.append("subagent() isolated delegation + timeout_seconds")
            building_blocks.append("Structured Output (output_type=ReproPlan)")

            # Stage 3: Policy-Gated Handoff + WRITE_SAFE Test Stub Writer
            notify(
                "handoff",
                "Exercising Handoff + ActionPolicy approval gate "
                f"({'allow_once' if self.options.approve_write else 'deny (dry-run)'})",
            )
            t2 = time.perf_counter()
            stub_write_status, handoff_stage = self._run_policy_gated_stub_handoff(
                runtime=runtime,
                config_path=config_path,
                home_root=home_root,
                data_root=data_root,
                agent_id=spec.agent_id,
                session_id=session_id,
                tools_suite=tools_suite,
                repro_plan=repro_plan,
                approvals=approvals,
                notify=notify,
                cancel_event=cancel_event,
            )
            handoff_stage.duration_ms = int((time.perf_counter() - t2) * 1000)
            stages.append(handoff_stage)
            building_blocks.append("Handoff(target=stub_writer) + approval_callback")

            # Stage 4: Typed Iterator Streaming via APIRuntime.submit_turn() on shared session
            notify("summary", "Streaming Executive Summary via APIRuntime.submit_turn() (TurnChunk iterator)")
            t3 = time.perf_counter()
            executive_summary, summary_stage = _call_with_rate_limit_retry(
                lambda: self._run_submitted_summary_turn(
                    runtime=runtime,
                    agent_id=spec.agent_id,
                    session_id=session_id,
                    issue=issue,
                    classification=classification,
                    repro_plan=repro_plan,
                    stub_write_status=stub_write_status,
                    cancel_event=cancel_event,
                ),
                stage_label="summary",
                notify=notify,
                cancel_event=cancel_event,
            )
            summary_stage.duration_ms = int((time.perf_counter() - t3) * 1000)
            stages.append(summary_stage)
            building_blocks.append("APIRuntime.submit_turn() + RuntimeTurnHandle.stream(TurnChunk)")
            building_blocks.append("Durable SQLite Session continuity (shared session_id)")

        total_ms = int((time.perf_counter() - started_total) * 1000)
        written_path = tools_suite.written_files[0] if tools_suite.written_files else None
        display_written_path = (
            _portable_path(Path(written_path)) if written_path else None
        )

        telemetry = TelemetryEnvelope(
            openminion_version=OPENMINION_VERSION,
            minion_triage_version="0.1.0",
            provider=spec.name,
            agent_profile=spec.agent_id,
            model=resolved_model,
            repo_root=_portable_path(repo_root),
            issue_ref=issue.url or self.options.issue_source,
            total_duration_ms=total_ms,
            building_blocks_exercised=building_blocks,
            tool_invocations=list(tools_suite.invocations),
            approvals=approvals,
            stages=stages,
            runtime_posture_summary=posture_summary,
            stub_written_path=display_written_path,
        )

        return TriageReport(
            issue=issue,
            classification=classification,
            repro_plan=repro_plan,
            executive_summary=executive_summary,
            stub_write_status=stub_write_status,
            stub_written_path=written_path,
            telemetry=telemetry,
        )

    def _run_policy_gated_stub_handoff(
        self,
        *,
        runtime: APIRuntime,
        config_path: Path,
        home_root: Path,
        data_root: Path,
        agent_id: str,
        session_id: str,
        tools_suite: RepoToolSuite,
        repro_plan: ReproPlan,
        approvals: list[ApprovalRecord],
        notify: Callable[[str, str], None],
        cancel_event: Event | None,
    ) -> tuple[str, StageTelemetry]:
        """Exercise Handoff + WRITE_SAFE @tool through OpenMinion's ActionPolicy.

        OpenMinion 0.1.24 requires a separate runtime instance for a Handoff target that
        registers its own temporary @tool functions to avoid cross-thread ToolRegistry lock
        deadlock; we construct a dedicated child APIRuntime sharing the isolated roots and
        close it immediately after the handoff completes.
        """
        approve_write = self.options.approve_write
        consumed_handoff = False
        consumed_write = False

        def write_approval_callback(
            tool_name: str, args: dict[str, Any], approval_id: str
        ) -> bool:
            nonlocal consumed_write
            allow = approve_write and tool_name == "write_test_stub" and not consumed_write
            if allow:
                consumed_write = True
            approvals.append(
                ApprovalRecord(
                    tool_name=tool_name,
                    approval_id=approval_id,
                    decision="allow_once" if allow else "deny",
                    args_keys=sorted(str(k) for k in args.keys()),
                )
            )
            return allow

        def handoff_approval_callback(
            tool_name: str, args: dict[str, Any], approval_id: str
        ) -> bool:
            nonlocal consumed_handoff
            allow = (
                approve_write
                and tool_name == "transfer_to_stub_writer"
                and not consumed_handoff
            )
            if allow:
                consumed_handoff = True
            approvals.append(
                ApprovalRecord(
                    tool_name=tool_name,
                    approval_id=approval_id,
                    decision="allow_once" if allow else "deny",
                    args_keys=sorted(str(k) for k in args.keys()),
                )
            )
            return allow

        child_runtime = APIRuntime.from_config_path(
            str(config_path),
            home_root=home_root,
            data_root=data_root,
            logging_mode="interactive",
        )
        try:
            stub_writer = Agent(
                name="stub_writer",
                agent_id=agent_id,
                runtime=child_runtime,
                session_id=f"{session_id}:stub-writer",
                instructions=(
                    "Write the requested reproduction test stub using write_test_stub "
                    "and report the written path concisely."
                ),
                tools=[tools_suite.write_test_stub],
                forced_tools=["write_test_stub"],
            )

            # Workaround for Upstream Finding #4: Handoff target.run() omits approval_callback
            original_target_run = stub_writer.run

            def _target_run_with_policy(message: Any, **kwargs: Any) -> Any:
                kwargs.setdefault("approval_callback", write_approval_callback)
                kwargs.setdefault("timeout_seconds", self.options.timeout_seconds)
                if cancel_event is not None:
                    kwargs.setdefault("cancel_event", cancel_event)

                def _run_stub_writer_attempt() -> Any:
                    nonlocal consumed_write
                    consumed_write = False
                    return original_target_run(message, **kwargs)

                return _call_with_rate_limit_retry(
                    _run_stub_writer_attempt,
                    stage_label="stub_writer",
                    notify=notify,
                    cancel_event=cancel_event,
                )

            stub_writer.run = _target_run_with_policy  # type: ignore[method-assign]

            coordinator = Agent(
                name="triage_coordinator",
                agent_id=agent_id,
                runtime=runtime,
                session_id=f"{session_id}:handoff",
                instructions=(
                    "Delegate writing the minimal test stub to the stub_writer peer agent."
                ),
                handoffs=[
                    Handoff(
                        target=stub_writer,
                        name="transfer_to_stub_writer",
                        description="Transfer the approved minimal test stub to stub_writer.",
                    )
                ],
                forced_tools=["transfer_to_stub_writer"],
            )

            stub_prompt = (
                f"TARGET_PATH: {repro_plan.suggested_test_path}\n"
                f"FRAMEWORK: {repro_plan.test_framework}\n"
                "Write this minimal reproduction test stub:\n"
                f"```{repro_plan.test_framework}\n{repro_plan.test_stub_code}\n```"
            )
            def _run_coordinator_turn() -> Any:
                nonlocal consumed_handoff
                if not tools_suite.written_files:
                    consumed_handoff = False
                return coordinator.run(
                    stub_prompt,
                    approval_callback=handoff_approval_callback,
                    timeout_seconds=self.options.timeout_seconds,
                    cancel_event=cancel_event,
                )

            handoff_result = _call_with_rate_limit_retry(
                _run_coordinator_turn,
                stage_label="handoff",
                notify=notify,
                cancel_event=cancel_event,
            )
        finally:
            child_runtime.close()

        if tools_suite.written_files:
            status = (
                f"APPROVED (allow_once): wrote stub to "
                f"{_portable_path(Path(tools_suite.written_files[0]))}"
            )
        elif not approve_write:
            status = (
                "DENIED BY POLICY (dry-run default): OpenMinion ActionPolicy blocked "
                "transfer_to_stub_writer / write_test_stub before any file was written. "
                "Re-run with --approve-write to persist the stub."
            )
        else:
            status = f"COMPLETED: {handoff_result.text.strip()[:220]}"

        stage = StageTelemetry(
            stage="policy_gated_stub_handoff",
            openminion_primitive="Handoff + WRITE_SAFE @tool + approval_callback",
            session_id=handoff_result.session_id,
            thread_id=handoff_result.thread_id,
            run_id=handoff_result.run_id,
            run_state=handoff_result.run_state,
            stats=dict(handoff_result.stats),
            metadata=_safe_metadata(handoff_result.metadata),
        )
        return status, stage

    def _run_submitted_summary_turn(
        self,
        *,
        runtime: APIRuntime,
        agent_id: str,
        session_id: str,
        issue: IssuePayload,
        classification: TriageClassification,
        repro_plan: ReproPlan,
        stub_write_status: str,
        cancel_event: Event | None = None,
    ) -> tuple[str, StageTelemetry]:
        """Exercise APIRuntime.submit_turn() + RuntimeTurnHandle.stream() typed chunks."""
        chunk_kinds: dict[str, int] = {}
        payload: dict[str, object] = {
            "agent_id": agent_id,
            "session_id": session_id,
            "deliver": False,
            "timeout_seconds": self.options.timeout_seconds,
            "override_system_prompt": (
                "MINION_STAGE:EXECUTIVE_SUMMARY\n"
                "Write a crisp 2-3 sentence engineering triage executive brief. "
                "Plain prose only, no markdown fences."
            ),
            "message": (
                f"Executive Triage Brief for {issue.repo}#{issue.number} ({issue.title}):\n"
                f"- Severity: {classification.severity} ({classification.root_cause_area})\n"
                f"- Root cause: {classification.suspected_root_cause}\n"
                f"- Verified files: {len([f for f in classification.verified_files if f.exists])}/"
                f"{len(classification.verified_files)}\n"
                f"- Test stub ({repro_plan.test_framework}): {repro_plan.suggested_test_path}\n"
                f"- Stub write policy outcome: {stub_write_status}"
            ),
        }

        handle = runtime.submit_turn(payload=payload)
        chunk_count = 0
        for chunk in handle.stream():
            if cancel_event is not None and cancel_event.is_set():
                handle.cancel()
                break
            chunk_count += 1
            if isinstance(chunk, TurnChunk):
                chunk_kinds[chunk.kind] = chunk_kinds.get(chunk.kind, 0) + 1
                if chunk.kind == "approval" and chunk.data.get("phase") == "requested":
                    handle.resolve_approval(
                        approval_id=str(chunk.data["approval_id"]),
                        decision="deny",
                    )

        response: TurnResponse = handle.result(timeout_s=self.options.timeout_seconds)
        resp_meta = dict(response.metadata or {})
        resp_stats = dict(response.stats or {})
        if response.telemetry is not None:
            resp_stats.setdefault("tokens_in", response.telemetry.tokens_in)
            resp_stats.setdefault("tokens_out", response.telemetry.tokens_out)
            resp_stats.setdefault("duration_ms", response.telemetry.duration_ms)
            resp_stats.setdefault("queue_wait_ms", response.telemetry.queue_wait_ms)
        stage = StageTelemetry(
            stage="executive_summary_stream",
            openminion_primitive="APIRuntime.submit_turn + RuntimeTurnHandle.stream(TurnChunk)",
            session_id=str(resp_meta.get("session_id") or session_id),
            thread_id=str(resp_meta.get("thread_id") or "").strip() or None,
            run_id=str(resp_meta.get("run_id") or "").strip() or None,
            run_state=str(resp_meta.get("run_state") or "completed"),
            stream_events=chunk_count,
            stats=resp_stats,
            metadata={
                "chunk_kinds": chunk_kinds,
                "trace_id": handle.trace_id,
                **_safe_metadata(resp_meta),
            },
        )
        return response.final_text.strip(), stage


def _classification_instructions() -> str:
    return (
        "MINION_STAGE:CLASSIFY\n"
        "You are MinionTriage, a precise engineering issue-triage agent.\n"
        "1. Always call verify_file_reference on every file path mentioned in the issue.\n"
        "2. Call read_code_excerpt on the primary existing file to ground your root-cause diagnosis.\n"
        "3. Return ONLY a single valid JSON object matching this exact schema:\n"
        '{"severity": "P0-Critical|P1-High|P2-Medium|P3-Low", '
        '"priority_rationale": "...", "root_cause_area": "...", '
        '"suspected_root_cause": "...", "confidence": 0.9, '
        '"verified_files": [{"path": "...", "exists": true, "line_count": 10, '
        '"matched_symbols": ["fn@L10"], "status": "verified|stale_or_missing|outside_workspace", '
        '"notes": "..."}], "recommended_labels": ["bug"]}\n'
        "Do NOT wrap the JSON in markdown fences or extra prose containing braces; "
        "use strict double-quoted JSON only."
    )


def _classification_prompt(issue: IssuePayload) -> str:
    return (
        f"Triage GitHub issue {issue.repo}#{issue.number}: {issue.title}\n"
        f"Author: {issue.author} | Labels: {', '.join(issue.labels) or 'none'}\n"
        f"Candidate files extracted: {json.dumps(issue.candidate_files)}\n"
        f"Candidate symbols extracted: {json.dumps(issue.candidate_symbols)}\n\n"
        f"Issue Body:\n{issue.body}\n\n"
        "IMPORTANT OUTPUT FORMAT: After verifying every referenced file with "
        "verify_file_reference and reading the primary file with read_code_excerpt, "
        "your final reply MUST be ONLY a single valid RFC 8259 JSON object (no prose "
        "before or after, no markdown fences) with these exact keys:\n"
        '{"severity": "P0-Critical" | "P1-High" | "P2-Medium" | "P3-Low", '
        '"priority_rationale": "<string>", '
        '"root_cause_area": "<string>", '
        '"suspected_root_cause": "<string>", '
        '"confidence": <float between 0.0 and 1.0>, '
        '"verified_files": [{"path": "<string>", "exists": <bool>, "line_count": <int>, '
        '"matched_symbols": ["<symbol@Lline>"], '
        '"status": "verified" | "stale_or_missing" | "outside_workspace", '
        '"notes": "<string>"}], '
        '"recommended_labels": ["<string>"]}'
    )


def _repro_instructions() -> str:
    return (
        "MINION_STAGE:REPRO_PLAN\n"
        "You are a bounded reproduction-engineer subagent.\n"
        "Use read_code_excerpt if needed to confirm exact imports and signatures.\n"
        "Return ONLY a single valid JSON object matching this exact schema:\n"
        '{"environment_prerequisites": ["..."], "reproduction_steps": ["..."], '
        '"expected_behavior": "...", "actual_behavior": "...", '
        '"test_framework": "pytest|vitest", '
        '"suggested_test_path": "tests/test_repro_....py", '
        '"test_stub_code": "..."}\n'
        "Choose 'vitest' for .ts/.tsx/.js files and 'pytest' for .py files. "
        "Do NOT wrap the JSON in markdown fences or extra prose containing braces; "
        "use strict double-quoted JSON only."
    )


def _repro_prompt(issue: IssuePayload, classification: TriageClassification) -> str:
    return (
        f"Generate a deterministic minimal reproduction checklist and runnable test stub "
        f"for {issue.repo}#{issue.number}: {issue.title}\n"
        f"Classified severity: {classification.severity}\n"
        f"Root cause area: {classification.root_cause_area}\n"
        f"Suspected root cause: {classification.suspected_root_cause}\n"
        f"Verified files: {json.dumps([f.model_dump() for f in classification.verified_files])}\n\n"
        "IMPORTANT OUTPUT FORMAT: Your final reply MUST be ONLY a single valid RFC 8259 "
        "JSON object (no prose before or after, no markdown fences) with these exact keys:\n"
        '{"environment_prerequisites": ["<string>"], '
        '"reproduction_steps": ["<string>"], '
        '"expected_behavior": "<string>", '
        '"actual_behavior": "<string>", '
        '"test_framework": "pytest" | "vitest", '
        '"suggested_test_path": "<relative test path (.py for pytest, .test.ts for vitest)>", '
        '"test_stub_code": "<string>"}'
    )


def _collect_runtime_diagnostics(runtime: APIRuntime) -> dict[str, Any]:
    summary: dict[str, Any] = {}
    try:
        posture = runtime.runtime_posture()
        summary["runtime_mode"] = posture.get("runtime_mode")
        summary["canonical_turn_path_steps"] = len(posture.get("canonical_turn_path") or [])
    except Exception as exc:  # noqa: BLE001
        summary["runtime_posture_error"] = str(exc)
    try:
        inventory = runtime.tool_inventory_report()
        summary["builtin_tools_discovered"] = len(inventory)
    except Exception as exc:  # noqa: BLE001
        summary["tool_inventory_error"] = str(exc)
    return summary


def _portable_path(path: Path) -> str:
    try:
        return path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return str(path)


def _safe_metadata(metadata: dict[str, Any]) -> dict[str, Any]:
    keep = ("request_id", "thread_id", "respond_kind", "provider", "model", "turn_id")
    return {k: metadata[k] for k in keep if k in metadata}


_T = TypeVar("_T")


def _call_with_rate_limit_retry(
    fn: Callable[[], _T],
    *,
    stage_label: str,
    notify: Callable[[str, str], None],
    cancel_event: Event | None = None,
    delays_seconds: tuple[float, ...] = (32.0, 48.0),
) -> _T:
    """Retry an OpenMinion turn on transient HTTP 429 RATE_LIMITED or single JSON formatting glitch."""
    retried_validation = False
    attempt = 0
    while True:
        try:
            return fn()
        except AgentOutputValidationError:
            if retried_validation:
                raise
            retried_validation = True
            notify(
                "retry",
                f"Provider output failed strict JSON validation during {stage_label}; retrying once...",
            )
        except ProviderError as exc:
            if exc.code != "RATE_LIMITED" or attempt >= len(delays_seconds):
                raise
            delay = delays_seconds[attempt]
            attempt += 1
            notify(
                "rate-limit",
                f"Provider returned HTTP 429 (RATE_LIMITED) during {stage_label} "
                f"(retry {attempt}/{len(delays_seconds)} after {int(delay)}s RPM cooldown)...",
            )
            if cancel_event is not None:
                if cancel_event.wait(timeout=delay):
                    raise
            else:
                time.sleep(delay)

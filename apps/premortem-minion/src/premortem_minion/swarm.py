"""PreMortemMinion 3-minion OpenMinion orchestration pipeline."""

from __future__ import annotations

import json
from pathlib import Path
import shutil
import tempfile
from typing import Any, Callable
from uuid import uuid4

from openminion import Agent, subagent

from premortem_minion.models import (
    ChaosAttackPlan,
    CrashEvidence,
    PatchProposal,
    PreMortemRunSummary,
    VerificationSummary,
)
from premortem_minion.providers import (
    DeterministicChaosProvider,
    create_openminion_runtime,
    deterministic_provider_context,
)
from premortem_minion.reporter import generate_reports
from premortem_minion.security import ApprovalGate, PermissionDeniedError
from premortem_minion.telemetry import SDKTelemetryRecorder
from premortem_minion.tools import ChaosWorkspaceContext, build_agent_tools


def default_demo_target_dir() -> Path:
    """Return the package directory containing the unpatched PulsePay demo target."""
    return Path(__file__).resolve().parent / "demo_target"


class PreMortemOrchestrator:
    """Coordinates SaboteurMinion, BreakerMinion, and SurgeonMinion via OpenMinion 0.1."""

    def __init__(
        self,
        *,
        target_dir: Path | None = None,
        output_dir: Path | None = None,
        provider: str = "deterministic",
        model: str | None = None,
        transport_mode: str = "auto",
        auto_approve_sandbox: bool = False,
        interactive: bool = False,
        in_place: bool = False,
        approval_callback: Callable[[str, dict[str, Any], str], bool] | None = None,
    ) -> None:
        self.source_target_dir = (target_dir or default_demo_target_dir()).resolve(strict=True)
        self.output_dir = (output_dir or Path.cwd() / "premortem_output").resolve(strict=False)
        self.provider = provider
        self.model = model
        self.transport_mode = transport_mode
        self.auto_approve_sandbox = auto_approve_sandbox
        self.interactive = interactive
        self.in_place = in_place
        self.custom_approval_callback = approval_callback
        self.telemetry = SDKTelemetryRecorder()

    def _record_known_sdk_findings(self) -> None:
        self.telemetry.record_sdk_friction(
            building_block="Agent.from_defaults",
            severity="medium",
            observation=(
                "Calling Agent() without config_path or runtime raises ConfigManagerError at "
                "openminion/base/config/manager.py:63 instead of falling back to in-memory defaults."
            ),
            workaround="Bootstrap APIRuntime via ConfigManager.load() on a temp agents.json.",
        )
        self.telemetry.record_sdk_friction(
            building_block="subagent(memory_posture=...)",
            severity="high",
            observation=(
                "Passing memory_posture='read_only_bounded' to openminion.subagent() raises "
                "ValueError('developer subagent memory grants are not bound in v1') at handoff.py:292."
            ),
            workaround="Keep memory_posture='none' and exchange structured MemoryBundle artifacts.",
        )
        self.telemetry.record_sdk_friction(
            building_block="APIRuntime._agent_services",
            severity="medium",
            observation=(
                "Passing instructions= or tools= on Agent creates a distinct cached AgentService at "
                "openminion/api/core/profiles.py:279 with a fresh LLMCTL instance instead of sharing runtime.llm_runtime.client."
            ),
            workaround="Register custom/replay providers via build_runtime_llm_handle factory hook.",
        )
        self.telemetry.record_sdk_friction(
            building_block="Handoff.approval_callback",
            severity="high",
            observation=(
                "openminion/api/handoff.py:169 (build_delegate_tool) invokes handoff.target.run(message) "
                "without forwarding the parent turn's approval_callback."
            ),
            workaround=(
                "Invoke child subagent(parent=...) directly with approval_callback=gate for "
                "write/chaos verification."
            ),
        )
        self.telemetry.record_sdk_friction(
            building_block="ToolRegistry.temporary_registration_scope",
            severity="high",
            observation=(
                "openminion/modules/tool/registry/__init__.py:98 raises RuntimeError('Temporary tool "
                "registration in a cross-thread shared-runtime handoff would deadlock') when a shared-runtime "
                "subagent with @tool functions runs nested inside a parent Agent turn."
            ),
            workaround=(
                "Run subagent(parent=surgeon, ...) sequentially immediately after surgeon.run() exits "
                "its temporary_registration_scope."
            ),
        )
        self.telemetry.record_sdk_friction(
            building_block="BrainRunner.submit_output_turns",
            severity="medium",
            observation=(
                "Adaptive BrainRunner issues internal submit_output turns (FreshnessContract, "
                "FinalizationStatus, ClosureJudgment) outside documented LLMProvider contracts."
            ),
            workaround="Handle single-tool ['submit_output'] requests explicitly in DeterministicChaosProvider.",
        )
        self.telemetry.record_sdk_friction(
            building_block="ProviderHistoryMessage.tool_truncation",
            severity="medium",
            observation=(
                "OpenMinion's active-state prompt composer truncates tool outputs beyond ~1,200 chars "
                "with '...[truncated]' inside ProviderHistoryMessage, breaking large JSON/source tool returns."
            ),
            workaround="Paginate read_target_source by line range, compact CrashEvidence JSON, and apply surgical edits_json patches.",
        )

    def _prepare_working_target(self, scratch_root: Path) -> Path:
        if self.in_place:
            return self.source_target_dir
        working_dir = scratch_root / "working_target"
        shutil.copytree(
            self.source_target_dir,
            working_dir,
            ignore=shutil.ignore_patterns("__pycache__", "*.pyc", ".venv"),
        )
        return working_dir

    def _assert_not_denied(self, agent_name: str) -> None:
        if self.telemetry.summary().get("approvals_denied", 0) > 0:
            raise PermissionDeniedError(
                f"{agent_name} execution denied by ApprovalGate (fail-closed)."
            )

    def run(self) -> PreMortemRunSummary:
        """Execute the 4-phase chaos -> crash -> patch -> re-verify pipeline."""
        run_id = f"pm_{uuid4().hex[:10]}"
        self._record_known_sdk_findings()

        with tempfile.TemporaryDirectory(prefix="premortem_run_") as tmp_str:
            scratch_root = Path(tmp_str)
            working_target_dir = self._prepare_working_target(scratch_root)
            memory_dir = scratch_root / "memory_bundles"
            memory_dir.mkdir(parents=True, exist_ok=True)
            runtime_dir = scratch_root / "openminion_runtime"

            gate = ApprovalGate(
                workspace_root=working_target_dir,
                auto_approve_sandbox=self.auto_approve_sandbox,
                interactive=self.interactive,
                custom_callback=self.custom_approval_callback,
                telemetry=self.telemetry,
            )

            ctx = ChaosWorkspaceContext(
                working_target_dir=working_target_dir,
                memory_dir=memory_dir,
                approval_gate=gate,
                telemetry=self.telemetry,
                transport_mode=self.transport_mode,
            )
            tools = build_agent_tools(ctx)

            def _execute_pipeline() -> PreMortemRunSummary:
                runtime = create_openminion_runtime(
                    runtime_dir=runtime_dir,
                    provider_name=self.provider,
                    model=self.model,
                    telemetry=self.telemetry,
                )
                session_id = f"premortem_{run_id}"
                try:
                    # Phase 1: SaboteurMinion (READ_ONLY)
                    saboteur = Agent(
                        name="SaboteurMinion",
                        runtime=runtime,
                        session_id=session_id,
                        instructions=(
                            "ROLE:SABOTEUR\n"
                            "You are SaboteurMinion, a read-only chaos-engineering planner. "
                            "Inspect target files with list_target_files and read_target_source, "
                            "identify realistic production failure scenarios, and return ChaosAttackPlan JSON."
                        ),
                        tools=[tools["list_target_files"], tools["read_target_source"]],
                        output_type=ChaosAttackPlan,
                    )
                    saboteur_result = saboteur.run(
                        json.dumps({"working_dir": str(working_target_dir)}),
                        approval_callback=gate,
                    )
                    attack_plan: ChaosAttackPlan = saboteur_result.output

                    # Phase 2: BreakerMinion (Attack unpatched service & persist MemoryBundle)
                    target_url = ctx.start_or_reload_target()
                    breaker = Agent(
                        name="BreakerMinion",
                        runtime=runtime,
                        session_id=session_id,
                        instructions=(
                            "ROLE:BREAKER\n"
                            "You are BreakerMinion. Execute chaos scenarios against the loopback "
                            "target using fire_chaos_attack and persist evidence using store_memory_bundle."
                        ),
                        tools=[tools["fire_chaos_attack"], tools["store_memory_bundle"]],
                        output_type=CrashEvidence,
                    )
                    breaker_prompt = json.dumps(
                        {
                            "target_url": target_url,
                            "scenarios": [s.model_dump(mode="json") for s in attack_plan.scenarios],
                        }
                    )
                    try:
                        breaker_result = breaker.run(breaker_prompt, approval_callback=gate)
                    except PermissionDeniedError:
                        raise
                    except Exception:
                        self._assert_not_denied("BreakerMinion")
                        raise
                    self._assert_not_denied("BreakerMinion")
                    before_evidence: CrashEvidence = ctx.before_evidence or breaker_result.output

                    # Phase 3: SurgeonMinion (Load MemoryBundle, inspect, apply minimal validated patch)
                    surgeon = Agent(
                        name="SurgeonMinion",
                        runtime=runtime,
                        session_id=session_id,
                        instructions=(
                            "ROLE:SURGEON\n"
                            "You are SurgeonMinion. Load before_patch MemoryBundle, inspect the "
                            "target source, apply a minimal validated patch via apply_target_patch, "
                            "and emit PatchProposal JSON."
                        ),
                        tools=[
                            tools["load_memory_bundle"],
                            tools["read_target_source"],
                            tools["apply_target_patch"],
                        ],
                        output_type=PatchProposal,
                    )
                    surgeon_prompt = json.dumps(
                        {
                            "reverify_url": target_url,
                            "scenarios": [s.model_dump(mode="json") for s in attack_plan.scenarios],
                        }
                    )
                    try:
                        surgeon_result = surgeon.run(surgeon_prompt, approval_callback=gate)
                    except PermissionDeniedError:
                        raise
                    except Exception:
                        self._assert_not_denied("SurgeonMinion")
                        raise
                    self._assert_not_denied("SurgeonMinion")
                    patch_proposal: PatchProposal = surgeon_result.output

                    # Phase 4: ReVerifyBreakerSubagent via OpenMinion subagent(parent=surgeon)
                    # Executed immediately after surgeon.run() exits its temporary_registration_scope
                    # to avoid the shared-runtime cross-thread deadlock in registry/__init__.py:98.
                    reverify_child = subagent(
                        parent=surgeon,
                        name="ReVerifyBreakerSubagent",
                        instructions=(
                            "ROLE:REVERIFY\n"
                            "You are the post-patch verification subagent. Re-run the exact chaos "
                            "scenarios against the patched target via fire_chaos_attack, store "
                            "MemoryBundle('after_patch'), and emit VerificationSummary JSON."
                        ),
                        tools=[tools["fire_chaos_attack"], tools["store_memory_bundle"]],
                        output_type=VerificationSummary,
                        timeout_seconds=60,
                        memory_posture="none",
                    )
                    child_ctx = reverify_child.subagent_context
                    self.telemetry.record_subagent_handoff(
                        parent_agent="SurgeonMinion",
                        child_agent=reverify_child.name,
                        context_id=child_ctx.context_id if child_ctx else "direct",
                        memory_posture=child_ctx.memory_posture if child_ctx else "none",
                        status="started",
                    )
                    reverify_url = ctx.start_or_reload_target()
                    reverify_prompt = json.dumps(
                        {
                            "target_url": reverify_url,
                            "scenarios": [s.model_dump(mode="json") for s in attack_plan.scenarios],
                        }
                    )
                    try:
                        reverify_result = reverify_child.run(reverify_prompt, approval_callback=gate)
                    except PermissionDeniedError:
                        raise
                    except Exception:
                        self._assert_not_denied("ReVerifyBreakerSubagent")
                        raise
                    self._assert_not_denied("ReVerifyBreakerSubagent")
                    after_verification: VerificationSummary = reverify_result.output
                    if ctx.after_evidence is not None:
                        after_verification.results = ctx.after_evidence.results
                    self.telemetry.record_subagent_handoff(
                        parent_agent="SurgeonMinion",
                        child_agent=reverify_child.name,
                        context_id=child_ctx.context_id if child_ctx else "direct",
                        memory_posture=child_ctx.memory_posture if child_ctx else "none",
                        status="completed",
                    )

                    patch_proposal.reverification_passed = after_verification.passed
                    patch_proposal.remaining_vulnerabilities = after_verification.vulnerabilities_remaining
                    patch_proposal.post_patch_results = after_verification.results

                    summary = PreMortemRunSummary(
                        run_id=run_id,
                        provider=self.provider,
                        transport_mode=ctx.effective_transport,
                        working_target_dir=str(working_target_dir),
                        attack_plan=attack_plan,
                        before_evidence=before_evidence,
                        patch_proposal=patch_proposal,
                        after_verification=after_verification,
                        report_path="",
                        dossier_path="",
                        sdk_version=self.telemetry.sdk_version,
                        telemetry_summary=self.telemetry.summary(),
                    )
                    report_path, dossier_path = generate_reports(
                        summary=summary,
                        telemetry=self.telemetry,
                        output_dir=self.output_dir,
                    )
                    summary.report_path = str(report_path)
                    summary.dossier_path = str(dossier_path)
                    return summary
                finally:
                    ctx.stop_target()
                    runtime.close()

            if self.provider == "deterministic":
                provider_impl = DeterministicChaosProvider()
                with deterministic_provider_context(provider_impl):
                    return _execute_pipeline()
            return _execute_pipeline()

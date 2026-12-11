"""End-to-end OpenMinion 0.1.25 multi-agent workflow for Cortensor Node & Inference Readiness Copilot."""

from __future__ import annotations

import json
import os
import shutil
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from openminion import (
    APIRuntime,
    Agent,
    AgentOutputValidationError,
    Handoff,
    ProviderError,
    TurnTimeoutError,
    subagent,
)

from .models import ReadinessAuditReport, RemediationPlan
from .ninerouter_compat import OpenAIGatewayCompatProxy
from .tools import (
    analyze_router_logs,
    apply_config_remediation,
    inspect_cortensor_config,
    probe_cortensor_endpoint,
    query_incident_memory,
    run_full_readiness_diagnostics,
)

ROOT = Path(__file__).resolve().parent.parent
SKILL_PATH = ROOT / "skills" / "cortensor-readiness-triage" / "SKILL.md"


def load_triage_skill() -> str:
    """Load the bundled Cortensor readiness triage SKILL.md recipe."""
    if SKILL_PATH.is_file():
        return SKILL_PATH.read_text(encoding="utf-8").strip()
    return ""


@dataclass
class CopilotRunSummary:
    report: ReadinessAuditReport
    plan: RemediationPlan
    handoff_denied_text: str
    handoff_approved_text: str
    approval_events: list[dict[str, Any]]
    session_id: str
    posture: dict[str, Any]
    bundle_saved_path: str
    skill_loaded: bool = True


def _is_under_fixtures(path: Path) -> bool:
    try:
        path.resolve().relative_to((ROOT / "fixtures").resolve())
        return True
    except ValueError:
        return False


def _prepare_runtime_config(
    runtime_config_path: str,
    agent_id: str | None,
    use_compat_proxy: bool,
) -> tuple[str, OpenAIGatewayCompatProxy | None, Path | None]:
    """Optionally spin up OpenAIGatewayCompatProxy and synthesize a runtime config pointing at it."""
    if not use_compat_proxy:
        return runtime_config_path, None, None

    cfg = json.loads(Path(runtime_config_path).read_text(encoding="utf-8"))
    target_agent = agent_id or cfg.get("default_agent")
    agent_cfg = (cfg.get("agents") or {}).get(target_agent or "", {})
    overrides = agent_cfg.get("provider_config_overrides") or {}
    upstream_base = overrides.get("base_url") or (cfg.get("providers") or {}).get("openai", {}).get("base_url", "")
    key_env = (
        overrides.get("api_key_env")
        or (cfg.get("providers") or {}).get("openai", {}).get("api_key_env")
        or "NINEROUTER_API_KEY"
    )
    api_key = os.environ.get(key_env, "") or overrides.get("api_key", "")
    model = overrides.get("model") or "ocg/minimax-m3"

    proxy = OpenAIGatewayCompatProxy(upstream_base, api_key, fallback_models=[model], request_timeout=90.0)
    proxy.__enter__()

    tmp_dir = Path(tempfile.mkdtemp(prefix="cortensor_compat_rt_"))
    compat_cfg = {
        "default_agent": target_agent,
        "enabled_channels": ["console"],
        "gateway": {"api_turn_timeout_seconds": 300},
        "providers": {
            "openai": {
                "api_key": "",
                "api_key_env": key_env,
                "base_url": proxy.base_url,
                "model": model,
                "timeout_seconds": 90,
                "temperature": 0.1,
            }
        },
        "agents": {
            target_agent: {
                "name": target_agent,
                "provider": "openai",
                "default_channel": "console",
                "thinking": "minimal",
            }
        },
    }
    rt_path = tmp_dir / "compat-agents.json"
    rt_path.write_text(json.dumps(compat_cfg, indent=2), encoding="utf-8")
    return str(rt_path), proxy, tmp_dir


def run_readiness_workflow(
    *,
    runtime_config_path: str,
    target_config_path: str,
    router_endpoint_url: str,
    router_log_path: str,
    incident_bundle_path: str,
    bundle_output_path: str | None = None,
    agent_id: str | None = None,
    session_id: str = "cortensor-readiness-session-1",
    apply_remediation: bool = True,
    allow_fixture_mutation: bool = False,
    low_roundtrip: bool = False,
    use_compat_proxy: bool = False,
    turn_timeout_seconds: float = 240.0,
    home_root: Path | None = None,
    data_root: Path | None = None,
) -> CopilotRunSummary:
    """
    Execute the full 6-building-block OpenMinion 0.1.25 Cortensor readiness pipeline:
      1. Shared APIRuntime + runtime_posture()
      2. Read-only @tool triage suite (+ optional low-roundtrip composite tool) + Pydantic ReadinessAuditReport
      3. Bounded subagent() remediation synthesis (RemediationPlan)
      4. Policy-gated Handoff(target=patch_executor) exercising WRITE_SAFE approval_callback (deny + allow_once)
      5. Durable session continuity & portable incident bundle snapshot (never mutating fixtures/ in-place)
      6. Bundled SKILL.md procedure loaded into coordinator context
    """
    target_path = Path(target_config_path)
    if apply_remediation and not allow_fixture_mutation and _is_under_fixtures(target_path):
        raise ValueError(
            f"Refusing to mutate fixture file in-place ({target_path}). "
            "Copy the fixture to a working path or pass --allow-fixture-mutation explicitly."
        )

    skill_text = load_triage_skill()
    skill_loaded = bool(skill_text)
    skill_excerpt = ""
    if skill_loaded:
        # Inject compact Recipe & Security Notes from bundled SKILL.md directly into agent instructions
        lines = [ln.strip() for ln in skill_text.splitlines() if ln.strip() and not ln.startswith("# ")]
        skill_excerpt = " ".join(lines[:10])[:650]

    eff_rt_path, proxy, tmp_rt_dir = _prepare_runtime_config(runtime_config_path, agent_id, use_compat_proxy)
    runtime: APIRuntime | None = None
    approval_events: list[dict[str, Any]] = []
    try:
        runtime = APIRuntime.from_config_path(
            eff_rt_path,
            home_root=home_root,
            data_root=data_root,
        )
        posture = runtime.runtime_posture()

        if low_roundtrip:
            triage_tools = [run_full_readiness_diagnostics]
            forced = ["run_full_readiness_diagnostics"]
            triage_prompt = (
                f"Call run_full_readiness_diagnostics(config_path='{target_config_path}', "
                f"router_endpoint_url='{router_endpoint_url}', log_path='{router_log_path}', "
                f"bundle_path='{incident_bundle_path}') and report the ReadinessAuditReport."
            )
            triage_instructions = (
                f"Skill procedure: {skill_excerpt} "
                "Call run_full_readiness_diagnostics once, then write one brief header line "
                "'Audit Report:' followed by a fenced ```json block matching ReadinessAuditReport "
                "(status, provider_mode, endpoint_reachable, findings, recommended_patches, "
                "verification_commands, executive_summary)."
            )
        else:
            triage_tools = [
                inspect_cortensor_config,
                probe_cortensor_endpoint,
                analyze_router_logs,
                query_incident_memory,
            ]
            forced = None
            triage_prompt = (
                f"Audit Cortensor deployment readiness:\n"
                f"- Target config: {target_config_path}\n"
                f"- Router endpoint: {router_endpoint_url}\n"
                f"- Router logs: {router_log_path}\n"
                f"- Incident memory bundle: {incident_bundle_path}\n"
                "Call all four read-only diagnostic tools, then return a valid ReadinessAuditReport JSON."
            )
            triage_instructions = (
                f"Skill procedure: {skill_excerpt} "
                "You are a Cortensor infrastructure diagnostics engineer. "
                "Inspect the config, probe the endpoint, analyze router logs, check incident memory, "
                "then write a brief header 'Audit Report:' followed by a fenced ```json ReadinessAuditReport block."
            )

        # Stage 1 & 2: Triage Coordinator + Bounded Subagent
        with Agent(
            name="cortensor-triage-coordinator",
            runtime=runtime,
            agent_id=agent_id,
            instructions=triage_instructions,
            tools=triage_tools,
            forced_tools=forced,
            output_type=ReadinessAuditReport,
            session_id=session_id,
        ) as coordinator:
            try:
                triage_res = coordinator.run(triage_prompt, timeout_seconds=turn_timeout_seconds)
            except (ProviderError, TurnTimeoutError, AgentOutputValidationError) as exc:
                raise RuntimeError(f"Triage stage failed ({type(exc).__name__}): {exc}") from exc

            report: ReadinessAuditReport = triage_res.output

            # Stage 3: Bounded isolated subagent synthesizing RemediationPlan
            architect = subagent(
                coordinator,
                name="remediation-architect",
                instructions=(
                    "You are a Cortensor remediation architect. Given a ReadinessAuditReport, "
                    "write a brief line 'Remediation Plan:' followed by a fenced ```json RemediationPlan block "
                    "with priority_order, safe_auto_patch, operator_notes, and requires_approval=true."
                ),
                output_type=RemediationPlan,
                timeout_seconds=turn_timeout_seconds,
            )
            plan_res = architect.run(
                f"Synthesize a RemediationPlan from this audit:\n{report.model_dump_json()}",
                timeout_seconds=turn_timeout_seconds,
            )
            plan: RemediationPlan = plan_res.output

        # Stage 4: Policy-gated Handoff demonstrating BOTH deny and allow_once on WRITE_SAFE mutation
        def make_operator_callback(allow: bool):
            def _decide(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
                approval_events.append({
                    "tool_name": tool_name,
                    "approval_id": approval_id,
                    "decision": "allow_once" if allow else "deny",
                    "args_keys": sorted(args.keys()),
                })
                return allow
            return _decide

        with Agent(
            name="patch_executor",
            runtime=runtime,
            agent_id=agent_id,
            instructions="Apply only safe validated Cortensor config remediation patches using apply_config_remediation.",
            tools=[apply_config_remediation],
            forced_tools=["apply_config_remediation"],
        ) as patch_executor:
            with Agent(
                name="remediation_dispatcher",
                runtime=runtime,
                agent_id=agent_id,
                instructions="Delegate config patch execution to patch_executor.",
                handoffs=[Handoff(target=patch_executor, description="Apply backup-protected Cortensor config fixes.")],
                forced_tools=["transfer_to_patch_executor"],
                session_id=session_id,
            ) as dispatcher:
                # 4a. Prove operator denial blocks Handoff cleanly
                denied_res = dispatcher.run(
                    f"Apply safe remediation patch to {target_config_path}",
                    approval_callback=make_operator_callback(False),
                    timeout_seconds=turn_timeout_seconds,
                )
                handoff_denied_text = denied_res.text

                # 4b. Prove operator allow_once authorizes Handoff + explicit WRITE_SAFE patch execution
                if apply_remediation:
                    dispatcher.run(
                        f"Delegate remediation review for {target_config_path}",
                        approval_callback=make_operator_callback(True),
                        timeout_seconds=turn_timeout_seconds,
                    )
                    approved_res = patch_executor.run(
                        f"Apply safe remediation patch to {target_config_path}",
                        approval_callback=make_operator_callback(True),
                        timeout_seconds=turn_timeout_seconds,
                    )
                    handoff_approved_text = approved_res.text
                else:
                    handoff_approved_text = "Skipped mutation (apply_remediation=False)."

        # Stage 5: Persist portable incident snapshot WITHOUT mutating fixtures/ in place
        src_bundle = Path(incident_bundle_path)
        if bundle_output_path:
            out_bundle = Path(bundle_output_path)
        elif _is_under_fixtures(src_bundle):
            out_bundle = ROOT / ".cortensor-copilot" / "incident-memory.json"
        else:
            out_bundle = src_bundle
        bundle_out = _append_incident_bundle(src_bundle, out_bundle, report)

        return CopilotRunSummary(
            report=report,
            plan=plan,
            handoff_denied_text=handoff_denied_text,
            handoff_approved_text=handoff_approved_text,
            approval_events=approval_events,
            session_id=session_id,
            posture=posture,
            bundle_saved_path=str(bundle_out),
            skill_loaded=skill_loaded,
        )
    finally:
        if runtime is not None:
            runtime.close()
        if proxy is not None:
            proxy.__exit__(None, None, None)
        if tmp_rt_dir is not None:
            shutil.rmtree(tmp_rt_dir, ignore_errors=True)


def _append_incident_bundle(source_path: Path, output_path: Path, report: ReadinessAuditReport) -> Path:
    output_path.parent.mkdir(parents=True, exist_ok=True)
    read_path = output_path if output_path.exists() else source_path
    if read_path.exists():
        data = json.loads(read_path.read_text(encoding="utf-8"))
    else:
        data = {"schema_version": "cortensor-incident-bundle.v1", "records": []}
    records = data.setdefault("records", [])
    records.append({
        "id": f"audit-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')}",
        "status": report.status,
        "provider_mode": report.provider_mode,
        "summary": report.executive_summary,
        "finding_ids": [f.id for f in report.findings],
        "tags": ["cortensor", "openminion-0.1.25", "readiness"],
    })
    output_path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    return output_path

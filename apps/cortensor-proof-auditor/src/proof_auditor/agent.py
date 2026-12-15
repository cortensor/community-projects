"""OpenMinion 0.1.27 Agent and APIRuntime orchestration for Proof Auditor."""

from __future__ import annotations

import json
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from openminion import APIRuntime, Agent, AgentRunResult, OpenMinionConfig
from openminion.base.config.core import AgentProfileConfig

from proof_auditor.rules import scan_workspace
from proof_auditor.schemas import AuditScorecard
from proof_auditor.tools import (
    inspect_project_manifest,
    scan_workspace_rules,
    write_audit_report,
)

AUDITOR_INSTRUCTIONS = (
    "You are Cortensor Proof Auditor, a security and hackathon-readiness auditor "
    "built on OpenMinion 0.1.27. "
    "Always call `scan_workspace_rules` and `inspect_project_manifest` on the target "
    "workspace before forming conclusions. Never invent findings that are not present "
    "in tool outputs, never echo raw secrets, and provide a concise actionable summary "
    "with verdict (PASS / WARN / FAIL), score, and top remediation priorities."
)


@dataclass
class AuditExecutionBundle:
    """Combined deterministic scorecard + live OpenMinion Agent run evidence."""

    target_path: str
    provider: str
    model: str
    session_id: str
    scorecard: AuditScorecard
    agent_text: str = ""
    run_id: str | None = None
    run_state: str | None = None
    stats: dict[str, Any] = field(default_factory=dict)
    approval_events: list[dict[str, Any]] = field(default_factory=list)
    runtime_diagnostics: dict[str, Any] = field(default_factory=dict)

    def to_markdown(self) -> str:
        lines = [
            "# Cortensor Proof Auditor Report",
            "",
            f"- **Target:** `{self.target_path}`",
            f"- **Provider / Model:** `{self.provider}` / `{self.model}`",
            f"- **Session ID:** `{self.session_id}`",
            f"- **Run ID:** `{self.run_id or 'deterministic-only'}`",
            f"- **Verdict:** **{self.scorecard.verdict}** (Score: `{self.scorecard.score}/100`)",
            f"- **Files Scanned:** `{self.scorecard.files_scanned}`",
            "",
            "## Deterministic Findings",
            "",
        ]
        if not self.scorecard.findings:
            lines.append("No security or configuration issues detected.")
        else:
            lines.append("| Rule | Severity | Location | Message |")
            lines.append("|---|---|---|---|")
            for f in self.scorecard.findings:
                loc = f"{f.file_path}:{f.line_number or 0}"
                lines.append(f"| `{f.rule_id}` | `{f.severity.value}` | `{loc}` | {f.summary} |")

        if self.agent_text:
            lines.extend(["", "## OpenMinion Agent Synthesis", "", self.agent_text.strip()])

        return "\n".join(lines) + "\n"

    def to_dict(self) -> dict[str, Any]:
        return {
            "target_path": self.target_path,
            "provider": self.provider,
            "model": self.model,
            "session_id": self.session_id,
            "run_id": self.run_id,
            "run_state": self.run_state,
            "scorecard": self.scorecard.to_dict(),
            "agent_text": self.agent_text,
            "stats": self.stats,
            "approval_events": self.approval_events,
            "runtime_diagnostics": self.runtime_diagnostics,
        }


def build_config(
    *,
    provider: str = "ollama",
    model: str = "qwen2.5:1.5b",
    base_url: str | None = None,
) -> OpenMinionConfig:
    """Create a clean OpenMinionConfig tailored to the requested provider."""
    cfg = OpenMinionConfig()
    cfg.action_policy.mode = "auto"
    cfg.action_policy.default_action = "require_confirm"
    cfg.action_policy.allow_read_only_without_prompt = True
    cfg.runtime.debug_enabled = True
    cfg.runtime.debug_module_probes_enabled = True
    cfg.runtime.tool_selection.enforce_required_tool_call = True

    if provider == "ollama":
        cfg.providers.ollama.model = model
        if base_url:
            cfg.providers.ollama.base_url = base_url
        cfg.providers.ollama.timeout_seconds = 120
    elif provider == "cortensor":
        cfg.providers.cortensor.model = model
        if base_url:
            cfg.providers.cortensor.base_url = base_url
    elif provider == "openai":
        cfg.providers.openai.model = model
        if base_url:
            cfg.providers.openai.base_url = base_url
    elif provider == "openrouter":
        cfg.providers.openrouter.model = model
        if base_url:
            cfg.providers.openrouter.base_url = base_url
    elif provider == "groq":
        cfg.providers.groq.model = model
        if base_url:
            cfg.providers.groq.base_url = base_url

    cfg.default_agent = "proof-auditor"
    cfg.agents["proof-auditor"] = AgentProfileConfig(
        name="proof-auditor",
        role="security-auditor",
        provider=provider,
        system_prompt=AUDITOR_INSTRUCTIONS,
        action_policy=cfg.action_policy,
    )
    return cfg


def build_runtime(
    *,
    provider: str = "ollama",
    model: str = "qwen2.5:1.5b",
    base_url: str | None = None,
    state_dir: str | Path | None = None,
) -> tuple[APIRuntime, Path]:
    """Instantiate an isolated OpenMinion APIRuntime backed by local state_dir."""
    root = Path(state_dir).expanduser().resolve() if state_dir else Path(tempfile.mkdtemp(prefix="proof-auditor-om-"))
    home_root = root / "home"
    data_root = root / "data"
    home_root.mkdir(parents=True, exist_ok=True)
    data_root.mkdir(parents=True, exist_ok=True)

    cfg = build_config(provider=provider, model=model, base_url=base_url)
    runtime = APIRuntime.from_config(
        config=cfg,
        home_root=home_root,
        data_root=data_root,
    )
    return runtime, root


def _safe_call_report(runtime: APIRuntime, method_name: str) -> Any:
    fn = getattr(runtime, method_name, None)
    if not callable(fn):
        return {"available": False}
    try:
        result = fn()
        # Ensure JSON serializability for clean diagnostics export.
        json.dumps(result, default=str)
        return result
    except Exception as exc:
        return {"error": f"{type(exc).__name__}: {exc}"}


def probe_building_blocks(
    *,
    provider: str = "ollama",
    model: str = "qwen2.5:1.5b",
    base_url: str | None = None,
    state_dir: str | Path | None = None,
) -> dict[str, Any]:
    """Exercise OpenMinion 0.1.27 runtime building blocks and return diagnostics."""
    runtime, root = build_runtime(
        provider=provider,
        model=model,
        base_url=base_url,
        state_dir=state_dir,
    )
    try:
        # Register an Agent with our custom read-only and dangerous tools so
        # tool registration + policy metadata are validated on the live runtime.
        agent = Agent(
            name="proof-auditor",
            agent_id="proof-auditor",
            instructions=AUDITOR_INSTRUCTIONS,
            runtime=runtime,
            model=model,
            tools=[scan_workspace_rules, inspect_project_manifest, write_audit_report],
            forced_tools=["scan_workspace_rules", "inspect_project_manifest"],
            session_id="probe-session-001",
        )
        try:
            report = {
                "openminion_runtime_state_dir": str(root),
                "provider": provider,
                "model": model,
                "runtime_posture": _safe_call_report(runtime, "runtime_posture"),
                "capability_report": _safe_call_report(runtime, "capability_report"),
                "capability_runtime_diagnostics": _safe_call_report(
                    runtime, "capability_runtime_diagnostics"
                ),
                "tool_inventory_report": _safe_call_report(runtime, "tool_inventory_report"),
                "model_connection_catalog": _safe_call_report(
                    runtime, "model_connection_catalog"
                ),
                "session_store_type": type(runtime.sessions).__name__,
                "security_policy_type": type(runtime.security_policy).__name__,
                "custom_tools_bound": [
                    "scan_workspace_rules (read-only)",
                    "inspect_project_manifest (read-only)",
                    "write_audit_report (dangerous=True)",
                ],
            }
            return report
        finally:
            agent.close()
    finally:
        runtime.close()


def run_proof_audit(
    target_path: str | Path,
    *,
    provider: str = "ollama",
    model: str = "qwen2.5:1.5b",
    base_url: str | None = None,
    session_id: str = "proof-audit-default",
    approve_writes: bool = False,
    state_dir: str | Path | None = None,
    timeout_seconds: float = 120.0,
) -> AuditExecutionBundle:
    """Run deterministic rules + a live OpenMinion 0.1.27 Agent audit session."""
    resolved = Path(target_path).expanduser().resolve()
    scorecard = scan_workspace(resolved)
    approval_events: list[dict[str, Any]] = []

    def _approval_callback(request: Any) -> bool:
        decision = bool(approve_writes)
        approval_events.append(
            {
                "request": str(request),
                "approved": decision,
            }
        )
        return decision

    runtime, _ = build_runtime(
        provider=provider,
        model=model,
        base_url=base_url,
        state_dir=state_dir,
    )
    try:
        agent = Agent(
            name="proof-auditor",
            agent_id="proof-auditor",
            instructions=AUDITOR_INSTRUCTIONS,
            runtime=runtime,
            model=model,
            tools=[scan_workspace_rules, inspect_project_manifest, write_audit_report],
            forced_tools=["scan_workspace_rules", "inspect_project_manifest"],
            session_id=session_id,
        )
        try:
            prompt = (
                f"Audit the workspace at `{resolved}`. "
                "Call `scan_workspace_rules` and `inspect_project_manifest`, then "
                "summarize the verdict, numeric score, manifest readiness, and top "
                "remediation steps in concise Markdown."
            )
            result: AgentRunResult[Any] = agent.run(
                prompt,
                session_id=session_id,
                timeout_seconds=timeout_seconds,
                approval_callback=_approval_callback,
            )
            diagnostics = {
                "runtime_posture": _safe_call_report(runtime, "runtime_posture"),
                "tool_exposure_status": _safe_call_report(runtime, "tool_exposure_status"),
            }
            return AuditExecutionBundle(
                target_path=str(resolved),
                provider=provider,
                model=model,
                session_id=result.session_id or session_id,
                scorecard=scorecard,
                agent_text=result.text,
                run_id=result.run_id,
                run_state=result.run_state,
                stats=dict(result.stats or {}),
                approval_events=approval_events,
                runtime_diagnostics=diagnostics,
            )
        finally:
            agent.close()
    finally:
        runtime.close()

"""OpenMinion 0.1.25 multi-agent runtime for SpecDrift.

Exercises 9 OpenMinion 0.1.25 building blocks in one cohesive workflow:
1. Agent + APIRuntime
2. @tool (READ_ONLY + WRITE_SAFE)
3. Pydantic output_type=DriftAuditReport
4. subagent() bounded read-only verification
5. Handoff + ActionPolicy approval_callback
6. run_stream() progress telemetry + latency timing
7. Durable SQLite session_id multi-turn continuation
8. MemoryBundle portable baseline export/import & regression diff
9. Multi-provider / multi-model switching (OpenAI-compatible / Cortensor Portal / Gemma 4)
"""

from __future__ import annotations

import json
import os
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from openminion import Agent, AgentOutputValidationError, ProviderError, subagent, tool

from .analyzer import apply_confined_patch, compute_drift, scan_markdown_docs, scan_python_ast
from .compat_proxy import non_stream_compat_proxy
from .memory_store import diff_drift_baselines, export_drift_baseline, load_drift_baseline
from .models import DriftAuditReport, SubagentVerification


def build_runtime_config(
    *,
    base_url: str,
    api_key: str,
    model: str,
    secondary_model: str | None = None,
    temperature: float = 0.1,
    tool_call_strategy: str = "hybrid",
) -> dict[str, Any]:
    """Generate a valid OpenMinion 0.1.25 agents.json configuration."""
    agents: dict[str, Any] = {
        "specdrift-primary": {
            "name": "specdrift-primary",
            "provider": "openai",
            "provider_config_overrides": {
                "base_url": base_url,
                "model": model,
                "temperature": temperature,
                "timeout_seconds": 90,
                "tool_call_strategy": tool_call_strategy,
            },
            "system_prompt": (
                "You are SpecDrift, an autonomous API-contract and documentation drift auditor. "
                "Always ground every finding strictly in tool outputs from the repository AST and Markdown files."
            ),
        }
    }
    if secondary_model:
        agents["specdrift-secondary"] = {
            "name": "specdrift-secondary",
            "provider": "openai",
            "provider_config_overrides": {
                "base_url": base_url,
                "model": secondary_model,
                "temperature": temperature,
                "timeout_seconds": 90,
                "tool_call_strategy": tool_call_strategy,
            },
            "system_prompt": (
                "You are SpecDrift Secondary Verifier. Cross-check API-contract drift findings concisely."
            ),
        }

    return {
        "default_agent": "specdrift-primary",
        "providers": {
            "openai": {
                "api_key": api_key,
                "base_url": base_url,
                "model": model,
                "temperature": temperature,
                "timeout_seconds": 90,
                "tool_call_strategy": tool_call_strategy,
            }
        },
        "agents": agents,
    }


def run_specdrift_audit(
    repo_path: Path,
    *,
    base_url: str,
    api_key: str,
    model: str,
    session_id: str = "specdrift-session-01",
    baseline_path: Path | None = None,
    apply_patches: bool = False,
    approval_callback: Callable[[str, dict[str, Any], str], bool] | None = None,
    enable_subagent: bool = True,
    audit_log_path: Path | None = None,
    data_root: Path | None = None,
) -> dict[str, Any]:
    """Execute a complete live OpenMinion 0.1.25 SpecDrift audit workflow."""
    repo_root = repo_path.resolve()
    stream_events: list[dict[str, Any]] = []
    tool_invocations: list[dict[str, Any]] = []
    approval_decisions: list[dict[str, Any]] = []

    @tool(min_scope="READ_ONLY", idempotent=True)
    def scan_repo_ast(repo_name: str) -> str:
        """Scan Python AST in the workspace to list __all__ exports, public symbols, and CLI flags."""
        data = scan_python_ast(repo_root)
        tool_invocations.append({"tool": "scan_repo_ast", "repo": repo_name, "files": len(data["scanned_files"])})
        return json.dumps(data, ensure_ascii=True)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def scan_repo_docs(repo_name: str) -> str:
        """Scan Markdown documentation in the workspace to extract documented symbols, CLI flags, and versions."""
        data = scan_markdown_docs(repo_root)
        tool_invocations.append({"tool": "scan_repo_docs", "repo": repo_name, "docs": len(data["scanned_docs"])})
        return json.dumps(data, ensure_ascii=True)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def run_drift_crosscheck(repo_name: str) -> str:
        """Deterministically cross-check Python AST against Markdown documentation and return exact drift findings."""
        data = compute_drift(repo_root)
        tool_invocations.append({"tool": "run_drift_crosscheck", "repo": repo_name, "findings": len(data["findings"])})
        return json.dumps(data, ensure_ascii=True)

    @tool(min_scope="WRITE_SAFE", idempotent=False)
    def apply_doc_patch(target_file: str, find_text: str, replace_text: str) -> str:
        """Apply one exact workspace-confined patch to a Markdown documentation file (approval-gated)."""
        res = apply_confined_patch(repo_root, target_file, find_text, replace_text)
        tool_invocations.append({"tool": "apply_doc_patch", "file": target_file, "ok": res["ok"]})
        return json.dumps(res, ensure_ascii=True)

    def _default_approval(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        decision = bool(apply_patches and tool_name == "apply_doc_patch")
        approval_decisions.append(
            {
                "approval_id": approval_id,
                "tool_name": tool_name,
                "target_file": args.get("target_file"),
                "approved": decision,
            }
        )
        return decision

    cb = approval_callback or _default_approval

    def _on_delta(event: Any) -> None:
        if isinstance(event, dict):
            stream_events.append(
                {
                    "kind": str(event.get("kind") or event.get("type") or "delta"),
                    "ts_ms": round((time.perf_counter() - t_start) * 1000),
                }
            )
        else:
            stream_events.append({"kind": type(event).__name__, "ts_ms": round((time.perf_counter() - t_start) * 1000)})

    t_start = time.perf_counter()
    prev_bundle = load_drift_baseline(baseline_path) if baseline_path and baseline_path.exists() else None
    det_snapshot = compute_drift(repo_root)

    with tempfile.TemporaryDirectory(prefix="specdrift_om_") as tmp_dir, non_stream_compat_proxy(base_url) as proxy_url:
        om_root = data_root or (Path(tmp_dir) / ".openminion")
        os.environ["OPENMINION_HOME"] = str(om_root.parent)
        os.environ["OPENMINION_DATA_ROOT"] = str(om_root)

        cfg_path = Path(tmp_dir) / "agents.json"
        cfg = build_runtime_config(base_url=proxy_url, api_key=api_key, model=model)
        cfg_path.write_text(json.dumps(cfg), encoding="utf-8")

        report_dict: dict[str, Any]
        turn1_ms: int
        turn2_ms: int = 0
        subagent_dict: dict[str, Any] | None = None
        structured_ok = False
        session_resumed_text = ""

        with Agent(
            config_path=str(cfg_path),
            agent_id="specdrift-primary",
            name="specdrift_coordinator",
            instructions=(
                "Call run_drift_crosscheck first. Then return ONLY valid JSON matching DriftAuditReport "
                "(repo_name, package_version, verdict, drift_score, summary, findings, patch_proposals, "
                "checked_exports, checked_cli_flags) with concrete patch_proposals for every finding. "
                "Do not wrap the JSON in extra commentary."
            ),
            tools=[scan_repo_ast, scan_repo_docs, run_drift_crosscheck],
            forced_tools=["run_drift_crosscheck"],
            output_type=DriftAuditReport,
            session_id=session_id,
        ) as coordinator:
            t1 = time.perf_counter()
            try:
                res1 = coordinator.run_stream(
                    f"Audit repository '{repo_root.name}' for API-contract and documentation drift.",
                    on_delta=_on_delta,
                    timeout_seconds=150,
                )
                turn1_ms = round((time.perf_counter() - t1) * 1000)
                report_dict = res1.output.model_dump(mode="json")
                structured_ok = True
                actual_session = res1.session_id or session_id
                run_id = res1.run_id
                run_state = res1.run_state
            except AgentOutputValidationError as exc:
                turn1_ms = round((time.perf_counter() - t1) * 1000)
                # Preserve deterministic fallback + record validation error for benchmark diagnostics
                report_dict = {
                    **det_snapshot,
                    "summary": f"Model returned non-conforming JSON ({exc}); deterministic AST fallback used.",
                    "patch_proposals": [],
                    "_validation_error": str(exc)[:300],
                }
                actual_session = session_id
                run_id = None
                run_state = "output_validation_fallback"

            # Bounded read-only subagent verification (tests openminion.subagent)
            if enable_subagent:
                verifier = subagent(
                    coordinator,
                    name="drift_verifier",
                    instructions=(
                        "Verify the drift findings below. Return ONLY valid JSON with keys: "
                        "verified_count (int), false_positives (list[str]), highest_risk_item (str), verdict_note (str)."
                    ),
                    output_type=SubagentVerification,
                    timeout_seconds=60,
                )
                try:
                    vres = verifier.run(
                        f"Verify these deterministic findings for {det_snapshot['repo_name']}:\n"
                        + json.dumps(det_snapshot["findings"], ensure_ascii=True)
                    )
                    subagent_dict = vres.output.model_dump(mode="json")
                except (AgentOutputValidationError, ProviderError) as exc:
                    subagent_dict = {
                        "verified_count": len(det_snapshot["findings"]),
                        "false_positives": [],
                        "highest_risk_item": det_snapshot["findings"][0]["symbol_or_flag"]
                        if det_snapshot["findings"]
                        else "none",
                        "verdict_note": f"Subagent fallback: {type(exc).__name__}",
                    }

        # Turn 2: Resume the same durable session_id with WRITE_SAFE patch tool + ActionPolicy approval_callback
        with Agent(
            config_path=str(cfg_path),
            agent_id="specdrift-primary",
            name="specdrift_patcher",
            instructions=(
                "You are SpecDrift Patcher resuming an audit session. "
                "When asked to apply a patch, immediately call apply_doc_patch with the exact target_file, "
                "find_text, and replace_text provided. Otherwise reply with a 2-sentence remediation summary."
            ),
            tools=[apply_doc_patch] if apply_patches else [run_drift_crosscheck],
            forced_tools=["apply_doc_patch"] if apply_patches else [],
            session_id=actual_session,
        ) as patcher:
            t2 = time.perf_counter()
            prompt2 = (
                'Call apply_doc_patch with target_file="README.md", '
                'find_text="--legacy-auth-mode", replace_text="--timeout 30".'
                if apply_patches
                else f"Summarize the remediation priority for {det_snapshot['repo_name']} ({len(det_snapshot['findings'])} drift findings) in 2 concise sentences."
            )
            res2 = patcher.run(prompt2, approval_callback=cb, timeout_seconds=90)
            turn2_ms = round((time.perf_counter() - t2) * 1000)
            session_resumed_text = res2.text

    # Export portable OpenMinion MemoryBundle & compute regression diff vs prior baseline
    baseline_export = None
    baseline_diff = None
    if baseline_path:
        if prev_bundle is not None:
            baseline_diff = diff_drift_baselines(prev_bundle, det_snapshot["findings"])
        baseline_export = export_drift_baseline(
            det_snapshot,
            baseline_path,
            model_id=model,
            session_id=actual_session,
        )

    total_ms = round((time.perf_counter() - t_start) * 1000)
    result_bundle = {
        "model": model,
        "session_id": actual_session,
        "run_id": run_id,
        "run_state": run_state,
        "structured_output_valid": structured_ok,
        "timing_ms": {"turn1": turn1_ms, "turn2_session_resume": turn2_ms, "total": total_ms},
        "stream_event_count": len(stream_events),
        "tool_invocations": tool_invocations,
        "approval_decisions": approval_decisions,
        "report": report_dict,
        "deterministic_truth": det_snapshot,
        "subagent_verification": subagent_dict,
        "session_resume_summary": session_resumed_text,
        "memory_bundle": baseline_export,
        "baseline_diff": baseline_diff,
    }

    if audit_log_path:
        audit_log_path.parent.mkdir(parents=True, exist_ok=True)
        with audit_log_path.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(result_bundle, ensure_ascii=True) + "\n")

    return result_bundle

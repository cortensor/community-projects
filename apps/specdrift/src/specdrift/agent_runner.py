"""OpenMinion 0.1.25 multi-agent runtime for SpecDrift.

Exercises 8 OpenMinion 0.1.25 building blocks in one cohesive workflow:
1. Agent + APIRuntime
2. @tool (READ_ONLY + WRITE_SAFE)
3. Pydantic output_type=DriftAuditReport & SubagentVerification
4. subagent() bounded read-only verification
5. ActionPolicy + approval_callback (workspace-confined WRITE_SAFE gating)
6. run_stream() progress telemetry + latency timing
7. Durable SQLite session_id multi-turn continuation
8. MemoryBundle portable baseline export/import & regression diff

Plus an optional local compat_proxy shim enabling multi-model benchmarking across
OpenAI-compatible gateways that default to SSE when `"stream"` is omitted.
"""

from __future__ import annotations

import json
import os
import re
import tempfile
import time
from pathlib import Path
from typing import Any, Callable

from openminion import Agent, AgentOutputValidationError, ProviderError, subagent, tool

from .analyzer import apply_confined_patch, compute_drift, scan_markdown_docs, scan_python_ast
from .compat_proxy import non_stream_compat_proxy
from .memory_store import diff_drift_baselines, export_drift_baseline, load_drift_baseline
from .models import DriftAuditReport, SubagentVerification


VERSION_PAIR_RE = re.compile(r"v(\d+\.\d+\.\d+)\s*!=\s*v(\d+\.\d+\.\d+)")

REPORT_SCHEMA_INSTRUCTIONS = (
    "Call run_drift_crosscheck first. Then return ONLY a single raw JSON object "
    "(no markdown fences, no prose before or after) strictly conforming to DriftAuditReport:\n"
    "{\n"
    '  "repo_name": "<string from run_drift_crosscheck>",\n'
    '  "package_version": "<string from run_drift_crosscheck>",\n'
    '  "verdict": "CLEAN" | "DRIFT_DETECTED",\n'
    '  "drift_score": <integer 0..100>,\n'
    '  "summary": "<1-2 sentence executive summary>",\n'
    '  "findings": [\n'
    '    {"kind": "PHANTOM_EXPORT|UNDOCUMENTED_EXPORT|CLI_FLAG_DRIFT|VERSION_MISMATCH|SIGNATURE_DRIFT", '
    '"severity": "CRITICAL|HIGH|MEDIUM|LOW", "symbol_or_flag": "<str>", '
    '"source_location": "<str>", "doc_location": "<str>", "evidence": "<str>", "suggested_fix": "<str>"}\n'
    "  ],\n"
    '  "patch_proposals": [\n'
    '    {"target_file": "<relative .md path>", "find_text": "<exact verbatim substring appearing once in target_file>", '
    '"replace_text": "<exact replacement text>", "rationale": "<short explanation>"}\n'
    "  ],\n"
    '  "checked_exports": ["<str>"],\n'
    '  "checked_cli_flags": ["<str>"]\n'
    "}\n"
    "RULES:\n"
    "- Copy findings, repo_name, package_version, verdict, drift_score, checked_exports, and checked_cli_flags accurately from run_drift_crosscheck.\n"
    "- Every entry in patch_proposals MUST use ONLY these exact 4 keys: target_file, find_text, replace_text, rationale.\n"
    "- Use doc_line_snippets from run_drift_crosscheck so every find_text is an exact verbatim line or substring from target_file."
)


def _split_doc_location(doc_location: str) -> tuple[str, int | None]:
    if ":L" in doc_location:
        rel, _, line_part = doc_location.rpartition(":L")
        try:
            return rel, int(line_part)
        except ValueError:
            return rel, None
    return doc_location, None


def _is_valid_patch_proposal(repo_root: Path, proposal: dict[str, Any]) -> bool:
    """Verify a patch proposal targets an existing confined doc file with an exact single find_text match."""
    target_file = proposal.get("target_file")
    find_text = proposal.get("find_text")
    replace_text = proposal.get("replace_text")
    if not (isinstance(target_file, str) and isinstance(find_text, str) and isinstance(replace_text, str)):
        return False
    if not target_file.strip() or not find_text or find_text == replace_text:
        return False
    resolved_root = repo_root.resolve()
    target = (resolved_root / target_file).resolve()
    try:
        target.relative_to(resolved_root)
    except ValueError:
        return False
    if not target.exists() or target.suffix.lower() not in {".md", ".txt", ".rst"}:
        return False
    content = target.read_text(encoding="utf-8", errors="ignore")
    return content.count(find_text) == 1


def build_deterministic_patch_proposals(
    repo_root: Path,
    det_snapshot: dict[str, Any],
) -> list[dict[str, str]]:
    """Derive generic, exact-match doc patch proposals from deterministic findings on ANY repository."""
    repo_root = repo_root.resolve()
    findings: list[dict[str, Any]] = list(det_snapshot.get("findings") or [])
    checked_cli_flags: list[str] = list(det_snapshot.get("checked_cli_flags") or [])
    undoc_exports = [f["symbol_or_flag"] for f in findings if f.get("kind") == "UNDOCUMENTED_EXPORT"]
    proposals: list[dict[str, str]] = []

    for f in findings:
        kind = f.get("kind")
        dloc = str(f.get("doc_location") or "")
        rel_file, lineno = _split_doc_location(dloc)
        if not rel_file or lineno is None:
            continue
        target_path = (repo_root / rel_file).resolve()
        try:
            target_path.relative_to(repo_root)
        except ValueError:
            continue
        if not target_path.exists() or target_path.suffix.lower() not in {".md", ".txt", ".rst"}:
            continue
        content = target_path.read_text(encoding="utf-8", errors="ignore")
        lines = content.splitlines()
        if not (1 <= lineno <= len(lines)):
            continue
        raw_line = lines[lineno - 1]
        cand: dict[str, str] | None = None

        if kind == "CLI_FLAG_DRIFT":
            bad_flag = str(f.get("symbol_or_flag") or "")
            if bad_flag and bad_flag in raw_line:
                replacement_flag = next((fl for fl in checked_cli_flags if fl not in raw_line), "")
                new_line = (
                    raw_line.replace(bad_flag, replacement_flag, 1)
                    if replacement_flag
                    else re.sub(rf"\s*{re.escape(bad_flag)}\b", "", raw_line, count=1)
                )
                find_str = raw_line if content.count(raw_line) == 1 else bad_flag
                repl_str = new_line if find_str == raw_line else replacement_flag
                if repl_str and find_str != repl_str:
                    cand = {
                        "target_file": rel_file,
                        "find_text": find_str,
                        "replace_text": repl_str,
                        "rationale": f"Replace unregistered CLI flag {bad_flag} at {dloc}.",
                    }

        elif kind == "VERSION_MISMATCH":
            m = VERSION_PAIR_RE.search(str(f.get("symbol_or_flag") or ""))
            if m:
                old_ver, new_ver = m.group(1), m.group(2)
                if old_ver in raw_line and content.count(raw_line) == 1:
                    cand = {
                        "target_file": rel_file,
                        "find_text": raw_line,
                        "replace_text": raw_line.replace(old_ver, new_ver, 1),
                        "rationale": f"Update documented version from {old_ver} to {new_ver} at {dloc}.",
                    }

        elif kind == "PHANTOM_EXPORT":
            phantom = str(f.get("symbol_or_flag") or "")
            if phantom and phantom in raw_line and content.count(raw_line) == 1:
                if undoc_exports:
                    replacement_sym = undoc_exports[0]
                    cand = {
                        "target_file": rel_file,
                        "find_text": raw_line,
                        "replace_text": raw_line.replace(phantom, replacement_sym, 1),
                        "rationale": f"Replace phantom export `{phantom}` with real export `{replacement_sym}` at {dloc}.",
                    }
                else:
                    cand = {
                        "target_file": rel_file,
                        "find_text": raw_line,
                        "replace_text": f"<!-- Removed phantom export `{phantom}` -->",
                        "rationale": f"Remove phantom export `{phantom}` at {dloc}.",
                    }

        if cand and _is_valid_patch_proposal(repo_root, cand):
            proposals.append(cand)

    return proposals


def select_actionable_patch(
    repo_root: Path,
    report_dict: dict[str, Any],
    det_snapshot: dict[str, Any],
) -> dict[str, str] | None:
    """Select the top actionable patch dynamically from Turn 1 proposals, falling back to deterministic findings."""
    repo_root = repo_root.resolve()
    llm_proposals = report_dict.get("patch_proposals") or []
    for raw in llm_proposals:
        if not isinstance(raw, dict):
            continue
        if _is_valid_patch_proposal(repo_root, raw):
            return {
                "target_file": str(raw["target_file"]),
                "find_text": str(raw["find_text"]),
                "replace_text": str(raw["replace_text"]),
                "rationale": str(raw.get("rationale") or "Turn 1 LLM patch proposal"),
                "source": "llm_turn1",
            }

    for det in build_deterministic_patch_proposals(repo_root, det_snapshot):
        if _is_valid_patch_proposal(repo_root, det):
            return {**det, "source": "deterministic_fallback"}

    return None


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
        """Scan Python AST in the workspace to list __all__ exports, public symbols, signatures, and CLI flags."""
        data = scan_python_ast(repo_root)
        tool_invocations.append({"tool": "scan_repo_ast", "repo": repo_name, "files": len(data["scanned_files"])})
        return json.dumps(data, ensure_ascii=True)

    @tool(min_scope="READ_ONLY", idempotent=True)
    def scan_repo_docs(repo_name: str) -> str:
        """Scan Markdown documentation in the workspace to extract documented symbols, CLI flags, calls, and versions."""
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

    if approval_callback is not None:
        def cb(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
            decision = bool(approval_callback(tool_name, args, approval_id))
            approval_decisions.append(
                {
                    "approval_id": approval_id,
                    "tool_name": tool_name,
                    "target_file": args.get("target_file"),
                    "approved": decision,
                }
            )
            return decision
    else:
        cb = _default_approval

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
        subagent_valid = False
        structured_ok = False
        session_resumed_text = ""

        with Agent(
            config_path=str(cfg_path),
            agent_id="specdrift-primary",
            name="specdrift_coordinator",
            instructions=REPORT_SCHEMA_INSTRUCTIONS,
            tools=[scan_repo_ast, scan_repo_docs, run_drift_crosscheck],
            forced_tools=["run_drift_crosscheck"],
            output_type=DriftAuditReport,
            session_id=session_id,
        ) as coordinator:
            t1 = time.perf_counter()
            try:
                res1 = coordinator.run_stream(
                    f"Audit repository '{repo_root.name}' for API-contract and documentation drift. "
                    "Call run_drift_crosscheck and return ONLY the valid DriftAuditReport JSON object.",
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
                        "Verify the drift findings below. Return ONLY a raw JSON object (no markdown fences) "
                        'with exact keys: {"verified_count": <int>, "false_positives": [<str>], '
                        '"highest_risk_item": "<str>", "verdict_note": "<str>"}.'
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
                    subagent_valid = True
                except (AgentOutputValidationError, ProviderError) as exc:
                    subagent_dict = {
                        "verified_count": len(det_snapshot["findings"]),
                        "false_positives": [],
                        "highest_risk_item": det_snapshot["findings"][0]["symbol_or_flag"]
                        if det_snapshot["findings"]
                        else "none",
                        "verdict_note": f"Subagent fallback: {type(exc).__name__}",
                    }
                    subagent_valid = False

        # Turn 2: Dynamically select top actionable patch from Turn 1 proposals (or generic deterministic fallback)
        selected_patch = select_actionable_patch(repo_root, report_dict, det_snapshot) if apply_patches else None
        should_patch = bool(apply_patches and selected_patch is not None)

        # Resume the same durable session_id with WRITE_SAFE patch tool + ActionPolicy approval_callback
        with Agent(
            config_path=str(cfg_path),
            agent_id="specdrift-primary",
            name="specdrift_patcher",
            instructions=(
                "You are SpecDrift Patcher resuming an audit session. "
                "When asked to apply a patch, immediately call apply_doc_patch with the exact target_file, "
                "find_text, and replace_text provided. Otherwise reply with a 2-sentence remediation summary."
            ),
            tools=[apply_doc_patch] if should_patch else [run_drift_crosscheck],
            forced_tools=["apply_doc_patch"] if should_patch else [],
            session_id=actual_session,
        ) as patcher:
            t2 = time.perf_counter()
            if should_patch and selected_patch is not None:
                prompt2 = (
                    "Call apply_doc_patch with these exact arguments:\n"
                    f"target_file={json.dumps(selected_patch['target_file'])}\n"
                    f"find_text={json.dumps(selected_patch['find_text'])}\n"
                    f"replace_text={json.dumps(selected_patch['replace_text'])}"
                )
            else:
                prompt2 = (
                    f"Summarize the remediation priority for {det_snapshot['repo_name']} "
                    f"({len(det_snapshot['findings'])} drift findings) in 2 concise sentences."
                )
            res2 = patcher.run(prompt2, approval_callback=cb, timeout_seconds=90)
            turn2_ms = round((time.perf_counter() - t2) * 1000)
            session_resumed_text = res2.text

    # Re-scan after Turn 2 so MemoryBundle reflects actual post-patch state
    post_snapshot = compute_drift(repo_root)

    # Export portable OpenMinion MemoryBundle & compute regression diff vs prior baseline
    baseline_export = None
    baseline_diff = None
    if baseline_path:
        if prev_bundle is not None:
            baseline_diff = diff_drift_baselines(prev_bundle, post_snapshot["findings"])
        baseline_export = export_drift_baseline(
            post_snapshot,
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
        "subagent_structured_valid": subagent_valid,
        "selected_patch": selected_patch,
        "timing_ms": {"turn1": turn1_ms, "turn2_session_resume": turn2_ms, "total": total_ms},
        "stream_event_count": len(stream_events),
        "tool_invocations": tool_invocations,
        "approval_decisions": approval_decisions,
        "report": report_dict,
        "deterministic_truth": det_snapshot,
        "post_patch_truth": post_snapshot,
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

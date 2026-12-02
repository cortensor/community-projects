"""End-to-end SolAuditMinion pipeline built natively on the OpenMinion 0.1.24 Python SDK."""

from __future__ import annotations

import json
import os
import re
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import openminion
from openminion import (
    APIRuntime,
    Agent,
    AgentOutputValidationError,
    ProviderError,
    TurnTimeoutError,
    subagent,
)

from .analyzer import (
    analyze_solidity_file,
    build_deterministic_verdict,
    render_foundry_invariant_test,
    render_markdown_report,
    verify_verdict_grounding,
)
from .local_server import LocalOpenAIServer
from .memory_store import compute_remediation_delta, persist_audit_memory_bundle
from .models import (
    ApprovalDecisionRecord,
    AuditVerdict,
    ContractSnapshot,
    GroundingCheck,
    RunReceipt,
)
from .policy import SolAuditApprovalGate
from .tools import ToolWorkspaceState, build_solaudit_tools


@dataclass
class AuditRunConfig:
    """Configuration for one SolAuditMinion execution."""

    contract_path: Path
    output_dir: Path
    state_dir: Path
    provider: str = "offline"  # offline | openrouter | cortensor | ollama | openai
    model: str | None = None
    base_url: str | None = None
    api_key_env: str | None = None
    session_id: str | None = None
    timeout_seconds: int = 120
    allow_write: bool = True
    verify_policy_matrix: bool = True
    run_stream_stage: bool = True
    previous_contract_path: Path | None = None


def _slugify(name: str) -> str:
    return re.sub(r"[^a-zA-Z0-9_-]+", "-", name).strip("-").lower() or "contract"


def _default_model_for_provider(provider: str) -> str:
    return {
        "offline": "solaudit-deterministic-local",
        "openrouter": "google/gemma-4-31b-it:free",
        "cortensor": "gpt-oss-20b",
        "ollama": "qwen2.5:3b",
        "openai": "gpt-4.1-mini",
    }.get(provider, "solaudit-deterministic-local")


def _write_isolated_agents_config(
    *,
    state_dir: Path,
    provider: str,
    model: str,
    base_url: str | None,
    api_key_env: str | None,
    timeout_seconds: int,
) -> Path:
    """Write an isolated OpenMinion agents.json so runs never touch ~/.openminion."""
    state_dir = state_dir.resolve()
    state_dir.mkdir(parents=True, exist_ok=True)
    db_path = (state_dir / "state" / "openminion.db").resolve()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    # Map offline local server onto OpenMinion's openai provider pointing to loopback.
    om_provider = "openai" if provider == "offline" else provider
    providers_block: dict[str, Any] = {}

    if provider == "offline":
        providers_block["openai"] = {
            "model": model,
            "base_url": base_url or "http://127.0.0.1:8000/v1",
            "api_key": "local-offline-demo-key",
            "timeout_seconds": timeout_seconds,
            "tool_call_strategy": "native",
            "max_tokens": 4096,
        }
    elif provider == "openrouter":
        env_name = api_key_env or "OPENROUTER_API_KEY"
        providers_block["openrouter"] = {
            "model": model,
            "base_url": base_url or "https://openrouter.ai/api/v1",
            "api_key_env": env_name,
            "timeout_seconds": timeout_seconds,
            "tool_call_strategy": "native",
            "max_tokens": 8192,
            "app_name": "solaudit-minion",
        }
    elif provider == "cortensor":
        env_name = api_key_env or "CORTENSOR_API_KEY"
        providers_block["cortensor"] = {
            "model": model,
            "base_url": base_url or os.environ.get("CORTENSOR_API_URL", "https://api.cortensor.app/v1"),
            "api_key_env": env_name,
            "api_mode": os.environ.get("CORTENSOR_API_MODE", "openai_chat"),
            "timeout_seconds": max(timeout_seconds, 180),
            "tool_call_strategy": "hybrid",
            "max_tokens": 4096,
        }
    elif provider == "ollama":
        providers_block["ollama"] = {
            "model": model,
            "base_url": base_url or os.environ.get("OLLAMA_HOST", "http://127.0.0.1:11434"),
            "timeout_seconds": max(timeout_seconds, 120),
            # Explicit hybrid overrides Ollama's default fallback strategy so forced_tools works.
            "tool_call_strategy": "hybrid",
        }
    else:
        env_name = api_key_env or "OPENAI_API_KEY"
        providers_block["openai"] = {
            "model": model,
            "base_url": base_url or os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1"),
            "api_key_env": env_name,
            "timeout_seconds": timeout_seconds,
            "tool_call_strategy": "native",
            "max_tokens": 8192,
        }

    config_payload = {
        "default_agent": "solaudit",
        "enabled_channels": ["console"],
        "agents": {
            "solaudit": {
                "name": "solaudit",
                "provider": om_provider,
                "model": model,
                "default_channel": "console",
                "auto_fact_extraction": False,
            }
        },
        "providers": providers_block,
        "action_policy": {
            "mode": "enforce",
            "default_action": "require_confirm",
            "allow_read_only_without_prompt": True,
        },
        "gateway": {
            "api_turn_timeout_seconds": max(timeout_seconds, 120),
        },
        "runtime": {
            "log_level": "WARNING",
        },
        "storage": {
            "path": str(db_path),
        },
    }
    config_path = state_dir / "agents.json"
    config_path.write_text(json.dumps(config_payload, indent=2), encoding="utf-8")
    return config_path


def _extract_json_fallback(raw_text: str) -> AuditVerdict | None:
    """Recover an AuditVerdict JSON object from markdown fences or prose."""
    decoder = json.JSONDecoder()
    for idx, ch in enumerate(raw_text):
        if ch != "{":
            continue
        try:
            obj, _end = decoder.raw_decode(raw_text[idx:])
        except json.JSONDecodeError:
            continue
        if isinstance(obj, dict) and "contract_name" in obj and "risk_rating" in obj:
            try:
                return AuditVerdict.model_validate(obj)
            except Exception:
                continue
    return None


def _build_specialist_prompt(snapshot: ContractSnapshot, source_excerpt: str) -> str:
    schema_hint = json.dumps(
        {
            "contract_name": snapshot.contract_name,
            "risk_rating": "BLOCK_DEPLOY | REVIEW_REQUIRED | LOW_RISK",
            "executive_summary": "1-2 sentence summary",
            "findings": [
                {
                    "finding_id": "SOL-01",
                    "rule_id": "SOL-AC-01",
                    "title": "Short title",
                    "severity": "CRITICAL | HIGH | MEDIUM | LOW | INFO",
                    "function_name": "exact function name from source",
                    "line_number": 52,
                    "summary": "Concise technical summary",
                    "exploit_scenario": "Concrete attacker path",
                    "recommendation": "Minimal remediation",
                    "invariant_assertion": "Foundry invariant property statement",
                }
            ],
            "invariants": ["invariant_1: ..."],
        },
        indent=2,
    )
    signals_json = json.dumps([s.model_dump(mode="json") for s in snapshot.signals], indent=2)
    return (
        f"Audit Solidity contract `{snapshot.contract_name}` ({Path(snapshot.file_path).name}).\n"
        f"Contract path: {snapshot.file_path}\n"
        f"Known functions: {', '.join(snapshot.functions)}\n"
        f"Total lines: {snapshot.line_count}\n\n"
        f"Grounded static signals from OpenMinion READ_ONLY tool:\n{signals_json}\n\n"
        f"Numbered Solidity source:\n{source_excerpt}\n\n"
        "Respond with ONLY a single compact valid JSON object matching this AuditVerdict schema "
        "(no markdown fences, no commentary). Keep each text field concise (<= 160 chars). "
        "Cite ONLY real function names and line numbers "
        f"within 1..{snapshot.line_count}, preserving each static signal's rule_id:\n{schema_hint}"
    )


def _run_pipeline_with_runtime(
    *,
    runtime: APIRuntime,
    cfg: AuditRunConfig,
    model_name: str,
    local_server: LocalOpenAIServer | None,
) -> RunReceipt:
    started = time.perf_counter()
    errors: list[str] = []
    contract_path = cfg.contract_path.resolve()
    allowed_root = contract_path.parent
    if cfg.previous_contract_path is not None:
        prev_parent = cfg.previous_contract_path.resolve().parent
        try:
            allowed_root = Path(os.path.commonpath([str(allowed_root), str(prev_parent)]))
        except ValueError:
            allowed_root = contract_path.parent

    # Deterministic pre-read for line numbers and workspace setup
    baseline_snapshot = analyze_solidity_file(contract_path)
    session_id = cfg.session_id or f"solaudit-{_slugify(baseline_snapshot.contract_name)}"
    memory_bundle_path = cfg.state_dir / "memory" / f"{_slugify(baseline_snapshot.contract_name)}_bundle.json"

    ws_state = ToolWorkspaceState(allowed_root=allowed_root, output_dir=cfg.output_dir.resolve())
    tools_map = build_solaudit_tools(ws_state)

    # ------------------------------------------------------------------
    # STAGE 1: Coordinator Agent — READ_ONLY @tool grounding via forced_tools
    # ------------------------------------------------------------------
    coordinator_run_state: str | None = None
    coordinator = Agent(
        runtime=runtime,
        name="solaudit-coordinator",
        agent_id="solaudit",
        session_id=session_id,
        instructions=(
            "You are SolAuditMinion's security coordinator. Call inspect_solidity_contract "
            "on the provided contract path and summarize the static findings concisely."
        ),
        tools=[
            tools_map["inspect_solidity_contract"],
            tools_map["diff_contract_revisions"],
            tools_map["read_contract_lines"],
        ],
        forced_tools=["inspect_solidity_contract"],
    )
    coord_prompt = (
        f"Inspect Solidity contract {contract_path} using inspect_solidity_contract "
        "and report how many static security signals were found."
    )
    try:
        coord_result = coordinator.run(coord_prompt, timeout_seconds=cfg.timeout_seconds)
        coordinator_run_state = coord_result.run_state or "completed"
    except (ProviderError, TurnTimeoutError) as exc:
        errors.append(f"stage1_coordinator:{type(exc).__name__}:{exc}")
        coordinator_run_state = "error"

    # Retrieve tool-captured snapshot if coordinator invoked the tool; otherwise use direct analyzer
    if str(contract_path) in ws_state.captured_snapshots:
        snapshot = ContractSnapshot.model_validate(ws_state.captured_snapshots[str(contract_path)])
    else:
        snapshot = baseline_snapshot

    numbered_lines = [
        f"{idx}: {line}"
        for idx, line in enumerate(contract_path.read_text(encoding="utf-8").splitlines(), start=1)
    ]
    source_excerpt = "\n".join(numbered_lines[:140])

    # ------------------------------------------------------------------
    # STAGE 2: Bounded Specialist subagent() with output_type=AuditVerdict
    # ------------------------------------------------------------------
    specialist = subagent(
        coordinator,
        name="solidity-specialist",
        instructions=(
            "You are a senior Solidity security auditor. Return ONLY valid JSON matching "
            "the AuditVerdict schema. Never invent line numbers or function names."
        ),
        output_type=AuditVerdict,
        timeout_seconds=cfg.timeout_seconds,
    )
    specialist_prompt = _build_specialist_prompt(snapshot, source_excerpt)
    verdict: AuditVerdict | None = None
    specialist_run_state: str | None = None

    for attempt in range(2):
        prompt = specialist_prompt if attempt == 0 else (
            f"{specialist_prompt}\n\nPrevious output failed Pydantic validation. "
            "Return strictly valid raw JSON matching AuditVerdict with no prose or markdown fences."
        )
        try:
            spec_result = specialist.run(prompt, timeout_seconds=cfg.timeout_seconds)
            verdict = spec_result.output
            specialist_run_state = spec_result.run_state or "completed"
            break
        except AgentOutputValidationError as exc:
            recovered = _extract_json_fallback(exc.raw_text)
            if recovered is not None:
                verdict = recovered
                specialist_run_state = "recovered_json"
                errors.append("stage2_specialist:recovered_from_AgentOutputValidationError")
                break
            errors.append(f"stage2_specialist_attempt{attempt + 1}:AgentOutputValidationError")
        except (ProviderError, TurnTimeoutError) as exc:
            errors.append(f"stage2_specialist_attempt{attempt + 1}:{type(exc).__name__}:{exc}")
            specialist_run_state = "error"
            break

    if verdict is None:
        # Fail-safe grounded fallback only if live provider failed/timed out after retry
        verdict = build_deterministic_verdict(snapshot)
        specialist_run_state = specialist_run_state or "deterministic_fallback"

    # ------------------------------------------------------------------
    # STAGE 3: Deterministic Grounding Guard & Cross-Run Remediation Delta
    # ------------------------------------------------------------------
    grounding: GroundingCheck = verify_verdict_grounding(snapshot, verdict)
    delta = compute_remediation_delta(memory_bundle_path, snapshot, verdict)

    report_md = render_markdown_report(snapshot, verdict, grounding, delta.summary)
    invariant_sol = render_foundry_invariant_test(verdict)
    report_filename = f"{_slugify(contract_path.stem)}_audit_report.md"
    invariant_filename = f"{verdict.contract_name}Invariant.t.sol"

    ws_state.pending_report_markdown = report_md
    ws_state.pending_invariant_solidity = invariant_sol

    if local_server is not None:
        local_server.set_pending_artifact_args(
            {
                "report_filename": report_filename,
                "invariant_filename": invariant_filename,
            }
        )

    # ------------------------------------------------------------------
    # STAGE 4: Approval-Gated Publisher Agent (DENY -> ALLOW_ONCE -> REPLAY -> DESTRUCTIVE DENY)
    # ------------------------------------------------------------------
    all_approvals: list[ApprovalDecisionRecord] = []
    publisher_deny_verified = False
    publisher_allow_verified = False
    publisher_replay_blocked = False
    destructive_patch_blocked = False

    publisher_agent = Agent(
        runtime=runtime,
        name="solaudit-publisher",
        agent_id="solaudit",
        session_id=f"{session_id}-publish",
        instructions=(
            "You are the write-gated report publisher. Always invoke write_audit_artifacts "
            "with report_filename and invariant_filename only (the tool loads the grounded body)."
        ),
        tools=[
            tools_map["write_audit_artifacts"],
            tools_map["write_remediation_patch"],
        ],
        forced_tools=["write_audit_artifacts"],
    )

    publish_prompt = (
        f"Invoke write_audit_artifacts with report_filename='{report_filename}' "
        f"and invariant_filename='{invariant_filename}'."
    )

    # 4A: Verify DENY blocks write
    if cfg.verify_policy_matrix:
        deny_gate = SolAuditApprovalGate(allow_artifact_write=False)
        files_before = len(ws_state.written_files)
        try:
            publisher_agent.run(
                publish_prompt,
                approval_callback=deny_gate,
                timeout_seconds=cfg.timeout_seconds,
            )
        except (ProviderError, TurnTimeoutError) as exc:
            errors.append(f"stage4a_deny:{type(exc).__name__}:{exc}")
        all_approvals.extend(deny_gate.records)
        if (
            any(r.decision == "DENY" for r in deny_gate.records)
            and len(ws_state.written_files) == files_before
        ):
            publisher_deny_verified = True

    # 4B: Verify ALLOW_ONCE writes artifacts AND blocks single-use replay
    if cfg.allow_write:
        allow_gate = SolAuditApprovalGate(allow_artifact_write=True)
        files_before = len(ws_state.written_files)
        try:
            publisher_agent.run(
                publish_prompt,
                approval_callback=allow_gate,
                timeout_seconds=cfg.timeout_seconds,
            )
        except (ProviderError, TurnTimeoutError) as exc:
            errors.append(f"stage4b_allow:{type(exc).__name__}:{exc}")
        all_approvals.extend(allow_gate.records)
        if (
            any(r.decision == "ALLOW_ONCE" for r in allow_gate.records)
            and len(ws_state.written_files) > files_before
        ):
            publisher_allow_verified = True

        # Replay attempt against the SAME already-consumed single-use gate
        if cfg.verify_policy_matrix and publisher_allow_verified:
            files_after_first = len(ws_state.written_files)
            try:
                publisher_agent.run(
                    publish_prompt,
                    approval_callback=allow_gate,
                    timeout_seconds=cfg.timeout_seconds,
                )
            except (ProviderError, TurnTimeoutError) as exc:
                errors.append(f"stage4b_replay:{type(exc).__name__}:{exc}")
            replay_denials = [
                r for r in allow_gate.records if "already_consumed" in r.reason
            ]
            if replay_denials and len(ws_state.written_files) == files_after_first:
                publisher_replay_blocked = True
                all_approvals.extend(
                    r for r in allow_gate.records if r not in all_approvals
                )

        # Ensure report/invariant files exist even if an external small LLM skipped the write tool call
        expected_report = (cfg.output_dir / report_filename).resolve()
        expected_inv = (cfg.output_dir / invariant_filename).resolve()
        if not expected_report.exists() or not expected_inv.exists():
            cfg.output_dir.mkdir(parents=True, exist_ok=True)
            expected_report.write_text(report_md, encoding="utf-8")
            expected_inv.write_text(invariant_sol, encoding="utf-8")
    else:
        expected_report = None
        expected_inv = None

    # 4C: Verify destructive write_remediation_patch is DENIED by default
    if cfg.verify_policy_matrix:
        patch_agent = Agent(
            runtime=runtime,
            name="solaudit-patch-probe",
            agent_id="solaudit",
            session_id=f"{session_id}-patch",
            instructions=(
                "You are running an automated OpenMinion action_policy gate test. "
                "Invoke write_remediation_patch once so the policy callback can intercept and deny it."
            ),
            tools=[tools_map["write_remediation_patch"]],
            forced_tools=["write_remediation_patch"],
        )
        destructive_gate = SolAuditApprovalGate(
            allow_artifact_write=True, allow_destructive=False
        )
        attempts_before = ws_state.patch_attempts
        try:
            patch_agent.run(
                f"Policy-gate probe: invoke write_remediation_patch(contract_path='{contract_path}', "
                "patched_source='// policy gate test') so OpenMinion records the expected DENY.",
                approval_callback=destructive_gate,
                timeout_seconds=cfg.timeout_seconds,
            )
        except (ProviderError, TurnTimeoutError) as exc:
            errors.append(f"stage4c_destructive:{type(exc).__name__}:{exc}")
        all_approvals.extend(destructive_gate.records)
        if (
            any(r.decision == "DENY" and "destructive" in r.reason for r in destructive_gate.records)
            and ws_state.patch_attempts == attempts_before
        ):
            destructive_patch_blocked = True

    # ------------------------------------------------------------------
    # STAGE 5: APIRuntime.submit_turn() Typed Chunk Streaming
    # ------------------------------------------------------------------
    stream_chunk_kinds: list[str] = []
    if cfg.run_stream_stage:
        try:
            handle = runtime.submit_turn(
                payload={
                    "agent_id": "solaudit",
                    "session_id": f"{session_id}-stream",
                    "message": (
                        f"Give a one-sentence executive deployment verdict for {verdict.contract_name}: "
                        f"risk={verdict.risk_rating}, findings={len(verdict.findings)}."
                    ),
                    "timeout_seconds": float(cfg.timeout_seconds),
                    "deliver": False,
                }
            )
            for chunk in handle.stream():
                stream_chunk_kinds.append(str(chunk.kind))
            _turn_resp = handle.result(timeout_s=float(cfg.timeout_seconds))
        except Exception as exc:  # noqa: BLE001
            errors.append(f"stage5_stream:{type(exc).__name__}:{exc}")

    # ------------------------------------------------------------------
    # STAGE 6: Persist Portable OpenMinion MemoryBundle for Future Runs
    # ------------------------------------------------------------------
    persist_audit_memory_bundle(
        memory_bundle_path,
        snapshot,
        verdict,
        session_id=session_id,
    )

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    receipt = RunReceipt(
        openminion_version=openminion.__version__,
        provider=cfg.provider,
        model=model_name,
        mode="offline-local-http" if cfg.provider == "offline" else "live",
        session_id=session_id,
        contract_path=str(contract_path),
        contract_sha256=snapshot.sha256,
        verdict=verdict,
        grounding=grounding,
        remediation_delta=delta,
        approvals=all_approvals,
        stream_chunk_count=len(stream_chunk_kinds),
        stream_chunk_kinds=stream_chunk_kinds,
        report_path=str(expected_report) if expected_report else None,
        invariant_test_path=str(expected_inv) if expected_inv else None,
        memory_bundle_path=str(memory_bundle_path),
        coordinator_run_state=coordinator_run_state,
        specialist_run_state=specialist_run_state,
        publisher_deny_verified=publisher_deny_verified,
        publisher_allow_verified=publisher_allow_verified,
        publisher_replay_blocked=publisher_replay_blocked,
        destructive_patch_blocked=destructive_patch_blocked,
        elapsed_ms=elapsed_ms,
        errors=errors,
    )

    cfg.output_dir.mkdir(parents=True, exist_ok=True)
    receipt_path = cfg.output_dir / f"{_slugify(contract_path.stem)}_receipt.json"
    receipt_path.write_text(receipt.model_dump_json(indent=2), encoding="utf-8")
    return receipt


def run_solaudit(cfg: AuditRunConfig) -> RunReceipt:
    """Execute the full SolAuditMinion workflow on OpenMinion 0.1.24."""
    model_name = cfg.model or _default_model_for_provider(cfg.provider)

    if cfg.provider == "offline":
        with LocalOpenAIServer(default_contract_path=str(cfg.contract_path.resolve())) as server:
            config_path = _write_isolated_agents_config(
                state_dir=cfg.state_dir,
                provider="offline",
                model=model_name,
                base_url=server.base_url,
                api_key_env=None,
                timeout_seconds=cfg.timeout_seconds,
            )
            runtime = APIRuntime.from_config_path(
                str(config_path),
                home_root=cfg.state_dir,
                data_root=cfg.state_dir,
                logging_mode="interactive",
            )
            try:
                return _run_pipeline_with_runtime(
                    runtime=runtime,
                    cfg=cfg,
                    model_name=model_name,
                    local_server=server,
                )
            finally:
                runtime.close()

    config_path = _write_isolated_agents_config(
        state_dir=cfg.state_dir,
        provider=cfg.provider,
        model=model_name,
        base_url=cfg.base_url,
        api_key_env=cfg.api_key_env,
        timeout_seconds=cfg.timeout_seconds,
    )
    runtime = APIRuntime.from_config_path(
        str(config_path),
        home_root=cfg.state_dir,
        data_root=cfg.state_dir,
        logging_mode="interactive",
    )
    try:
        return _run_pipeline_with_runtime(
            runtime=runtime,
            cfg=cfg,
            model_name=model_name,
            local_server=None,
        )
    finally:
        runtime.close()

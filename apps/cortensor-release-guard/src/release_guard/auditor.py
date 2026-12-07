"""OpenMinion APIRuntime + Agent execution coupled with deterministic AST gatekeeping."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Callable

from openminion import APIRuntime, Agent, AgentOutputValidationError

from release_guard.config import ProviderName, build_runtime_config, resolve_default_model
from release_guard.models import AuditReport, GateResult, VerificationStatus
from release_guard.tools import AuditToolContext, build_audit_tools
from release_guard.verifier import verify_audit_report

ApprovalHandler = Callable[[str, dict[str, Any], str], bool]


def _default_instructions() -> str:
    return (
        "You are a strict release audit engineer. Inspect the target repository using "
        "the read-only tools (list_repo_files, inspect_python_symbols, inspect_cli_flags, "
        "read_repo_file). If the release looks healthy, call emit_release_seal with the "
        "release tag, then output ONLY valid JSON matching AuditReport: "
        '{"target_repo": "<name>", "summary": "<text>", "proposed_verdict": "PASS"|"FAIL", '
        '"release_tag": "<tag>", "claims": [{"claim_id": "C1", '
        '"claim_type": "symbol"|"file"|"cli_flag"|"line_range", "file_path": "<relpath>", '
        '"symbol_name": "<optional>", "cli_flag": "<optional>", '
        '"statement": "<verified description>"}]}. '
        "Every claim MUST include claim_id and statement and cite only observed files/symbols/flags."
    )


def run_release_audit(
    repo_root: Path,
    prompt: str,
    *,
    home_root: Path | None = None,
    provider: ProviderName = "ollama",
    model: str | None = None,
    base_url: str | None = None,
    approve_seal: bool = True,
    approval_handler: ApprovalHandler | None = None,
    timeout_seconds: float = 90.0,
    ledger_path: Path | None = None,
) -> GateResult:
    """Run an OpenMinion Agent turn and enforce the deterministic Python verifier gate."""
    resolved_repo = repo_root.resolve()
    effective_home = (home_root or (resolved_repo / ".openminion_home")).resolve()
    cfg_path = build_runtime_config(
        home_root=effective_home,
        provider=provider,
        model=model,
        base_url=base_url,
    )

    approval_events: list[dict[str, object]] = []
    seal_approved = False

    def _on_approval(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        nonlocal seal_approved
        decision = approval_handler(tool_name, args, approval_id) if approval_handler else approve_seal
        approval_events.append(
            {
                "approval_id": approval_id,
                "tool_name": tool_name,
                "args": args,
                "approved": bool(decision),
            }
        )
        if tool_name == "emit_release_seal" and decision:
            seal_approved = True
        return bool(decision)

    ctx = AuditToolContext(repo_root=resolved_repo)
    tools, ctx = build_audit_tools(ctx)

    runtime = APIRuntime.from_config_path(
        str(cfg_path),
        home_root=effective_home,
        data_root=effective_home / ".openminion",
    )
    try:
        effective_model = resolve_default_model(provider, model)
        with Agent[str, AuditReport](
            runtime=runtime,
            name="release-guard",
            instructions=_default_instructions(),
            output_type=AuditReport,
            tools=tools,
        ) as agent:
            try:
                run_result = agent.run(
                    prompt,
                    timeout_seconds=timeout_seconds,
                    approval_callback=_on_approval,
                )
            except AgentOutputValidationError as exc:
                if provider == "echo":
                    raise
                repair_prompt = (
                    f"Your previous reply could not be parsed as AuditReport ({exc}).\n"
                    f"Previous reply: {exc.raw_text}\n"
                    f"Observed tools called: {ctx.calls}.\n"
                    "Do NOT explain in prose. Output ONLY a single valid JSON object with keys: "
                    "target_repo, summary, proposed_verdict ('PASS' or 'FAIL'), release_tag, "
                    "and claims (list of objects each having claim_id, "
                    "claim_type (MUST be one of exact lowercase strings: 'symbol', 'file', 'cli_flag', 'line_range'), "
                    "file_path, symbol_name or cli_flag, statement)."
                )
                with Agent[str, AuditReport](
                    runtime=runtime,
                    name="release-guard-formatter",
                    instructions=(
                        "Format the audit findings into a single valid AuditReport JSON object. "
                        "Every claim.claim_type MUST be one of exact lowercase strings: "
                        "'symbol', 'file', 'cli_flag', or 'line_range'. "
                        "Output raw JSON only with zero prose."
                    ),
                    output_type=AuditReport,
                    tools=[],
                    session_id=agent.session_id,
                ) as formatter:
                    run_result = formatter.run(
                        repair_prompt,
                        timeout_seconds=min(timeout_seconds, 45.0),
                    )
    finally:
        runtime.close()

    # Deterministic echo CI path cannot execute interactive approval prompts by itself;
    # operator policy only counts seal approval when emit_release_seal actually succeeded.
    if provider != "echo":
        effective_seal_approved = seal_approved and ctx.seal_requested
    else:
        effective_seal_approved = approve_seal

    gate = verify_audit_report(
        resolved_repo,
        run_result.output,
        provider=provider,
        model=str(effective_model),
        run_id=run_result.run_id,
        session_id=run_result.session_id,
        approval_events=approval_events,
        tool_calls=ctx.calls,
        seal_approved=effective_seal_approved,
        seal_token=ctx.seal_token or ("seal-echo-ci" if provider == "echo" else None),
    )

    out_ledger = ledger_path or (effective_home / ".openminion" / "audit_ledger.jsonl")
    out_ledger.parent.mkdir(parents=True, exist_ok=True)
    with out_ledger.open("a", encoding="utf-8") as fh:
        fh.write(gate.model_dump_json() + "\n")

    return gate


def gate_exit_code(result: GateResult) -> int:
    return 0 if result.status == VerificationStatus.APPROVED else 2

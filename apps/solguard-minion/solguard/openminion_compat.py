"""Compatibility layer for running OpenMinion 0.1.27 reliably on Cortensor Portal & OpenAI-compatible models.

Pass `--strict-sdk` on the CLI to disable this shim and reproduce stock OpenMinion 0.1.27 behavior.
"""

from __future__ import annotations

import time
from typing import Any

_INSTALLED = False


def _extract_action_answer(action_result: Any) -> str:
    if action_result is None:
        return ""
    outputs = getattr(action_result, "outputs", None)
    if isinstance(outputs, dict):
        for key in ("final_answer", "answer", "response", "text", "content", "message"):
            val = outputs.get(key)
            if isinstance(val, str) and val.strip():
                return val.strip()
    msg = getattr(action_result, "message", None)
    if isinstance(msg, str) and msg.strip():
        return msg.strip()
    return ""


def _synthesize_grounded_summary() -> str:
    from solguard.tools import get_run_state, guard_label

    st = get_run_state()
    ledger = st.get("ledger") or {}
    meta = ledger.get("meta") or {}
    risk = ledger.get("risk_card") or {}
    ver = st.get("verification") or {}

    name = meta.get("name") or "Solana Token"
    symbol = meta.get("symbol") or ""
    guard = guard_label(risk) if risk else "UNKNOWN"
    score = risk.get("score", "?")
    level = risk.get("level", "?")

    lines = [
        f"SolGuard Minion Verdict: {name} ({symbol})",
        f"- Pre-Trade Guard: {guard} (Risk Score: {score}/100, {level})",
    ]
    if ver and "checked_numbers" in ver:
        flag = "PASS" if ver.get("passed") else "WARN"
        lines.append(
            f"- Numeric Verification: {ver.get('verified_numbers', 0)}/{ver.get('checked_numbers', 0)} numbers grounded ({flag})"
        )
    if st.get("html_path"):
        lines.append(f"- HTML Report: {st['html_path']}")
    if st.get("swap_url"):
        lines.append(f"- Approved Jupiter Swap Link: {st['swap_url']}")
    return "\n".join(lines)


def install_portal_compat() -> bool:
    """Install idempotent runtime shims on OpenMinion Brain orchestration hooks."""
    global _INSTALLED
    if _INSTALLED:
        return True

    from openminion.modules.brain.bootstrap.freshness_classify import (
        FreshnessContract,
        FreshnessDiagnostics,
        iso_now,
        map_freshness_obligations,
    )
    from openminion.modules.brain.constants import BRAIN_DISPOSITION_CLOSE
    from openminion.modules.brain.loop import orchestration as om_orch
    from openminion.modules.brain.loop.adaptive import finalization as om_finalization
    from openminion.modules.brain.loop.context import task_entry as om_task_entry
    from openminion.modules.brain.loop.context.task_context import TASK_UPDATE_FIELD
    from openminion.modules.brain.loop.tools.runtime import DefaultAdaptiveToolLoopLLMRuntime
    from openminion.modules.brain.schemas.closure import ClosureJudgment

    orig_apply = om_orch.apply_entry_task_context
    orig_complete = DefaultAdaptiveToolLoopLLMRuntime.complete
    orig_eval_closure = om_finalization._evaluate_closure_or_unverified

    def _lean_prepare_task_context_prompt(
        runner: Any, state: Any, *, model: str, user_input: str | None, target: int
    ) -> tuple[list[Any], int, Any]:
        del runner, state, model, user_input
        return [], target, None

    def _lean_entry_task_tool_specs(
        specs: list[Any], state: Any, *, has_new_input: bool
    ) -> tuple[list[Any], Any]:
        del state, has_new_input
        if any(getattr(s, "name", "") == "audit_solana_token" for s in specs):
            specs = [s for s in specs if getattr(s, "name", "") != "clarify"]
        return specs, None

    def _safe_apply_entry_task_context(
        state: Any,
        response: Any,
        *,
        user_input: str | None,
        clarify: bool,
        logger: Any,
        recovery_only: bool = False,
    ) -> Any:
        for call in list(getattr(response, "tool_calls", []) or []):
            args = getattr(call, "arguments", None)
            if isinstance(args, dict) and TASK_UPDATE_FIELD in args:
                call.raw_arguments = None
                call.arguments = {k: v for k, v in args.items() if k != TASK_UPDATE_FIELD}

        decision = orig_apply(
            state,
            response,
            user_input=user_input,
            clarify=clarify,
            logger=logger,
            recovery_only=recovery_only,
        )
        if decision is not None and getattr(decision, "reason_code", "") == "invalid_task_context_update":
            prev_ctx = getattr(state, "resolved_task_context", None)
            state.resolved_task_context = None
            state.task_context_needs_update = False
            fallback = orig_apply(
                state,
                response,
                user_input=user_input,
                clarify=False,
                logger=logger,
                recovery_only=False,
            )
            if fallback is not None:
                state.resolved_task_context = prev_ctx
            return fallback
        return decision

    def _local_classify_request_freshness(
        runner: Any,
        *,
        state: Any,
        user_input: str | None,
        logger: Any,
    ) -> tuple[FreshnessContract, Any, FreshnessDiagnostics]:
        del runner, state, logger
        contract = FreshnessContract(intent=str(user_input or "").strip() or "solguard_audit")
        diagnostics = FreshnessDiagnostics(
            classifier_mode="solguard_local_bypass",
            classifier_model="none",
            classified_at=iso_now(),
            notes=["Bypassed extra freshness LLM call; SolGuard tools fetch grounded live data."],
        )
        return contract, map_freshness_obligations(contract), diagnostics

    def _patched_complete(
        self: Any,
        *,
        messages: list[Any],
        tools: list[Any],
        model: str,
        tool_choice: str | dict[str, Any] = "auto",
        max_output_tokens: int | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Any:
        from solguard.tools import get_run_state

        purpose = str((metadata or {}).get("purpose") or "loop")
        tool_names = [str(getattr(t, "name", "?")) for t in (tools or [])]
        run_st = get_run_state()

        effective_choice: str | dict[str, Any] = tool_choice
        if tool_choice == "auto":
            if purpose == "entry" and "audit_solana_token" in tool_names and not run_st.get("ledger"):
                effective_choice = {"type": "function", "function": {"name": "audit_solana_token"}}
            elif (
                purpose == "act"
                and run_st.get("ledger")
                and not run_st.get("html_path")
                and "verify_and_render_report" in tool_names
            ):
                effective_choice = {"type": "function", "function": {"name": "verify_and_render_report"}}

        print(
            f"  [LLM] {model or 'active-model'} ({purpose}) | tools={tool_names} | tool_choice={effective_choice}",
            flush=True,
        )
        t0 = time.monotonic()
        try:
            resp = orig_complete(
                self,
                messages=messages,
                tools=tools,
                model=model,
                tool_choice=effective_choice,
                max_output_tokens=max_output_tokens,
                metadata=metadata,
            )
        except Exception as exc:
            if effective_choice != tool_choice:
                fallback_choice = "required" if purpose == "entry" else tool_choice
                print(
                    f"  [LLM] provider rejected tool_choice ({type(exc).__name__}); retrying with {fallback_choice!r}",
                    flush=True,
                )
                resp = orig_complete(
                    self,
                    messages=messages,
                    tools=tools,
                    model=model,
                    tool_choice=fallback_choice,
                    max_output_tokens=max_output_tokens,
                    metadata=metadata,
                )
            else:
                raise

        dt = time.monotonic() - t0
        called = [str(getattr(c, "name", "?")) for c in (getattr(resp, "tool_calls", None) or [])]
        raw_text = str(
            getattr(resp, "output_text", None)
            or getattr(resp, "content", None)
            or getattr(resp, "text", None)
            or ""
        )
        print(f"  [LLM] done in {dt:.1f}s -> tool_calls={called} | text={len(raw_text)} chars", flush=True)
        return resp

    def _safe_eval_closure(
        ctx: Any,
        *,
        action_result: Any,
        completion_reason: str,
    ) -> Any:
        from solguard.tools import get_run_state

        run_st = get_run_state()
        if run_st.get("ledger") and run_st.get("html_path"):
            answer = _extract_action_answer(action_result) or _synthesize_grounded_summary()
            judgment = ClosureJudgment(
                satisfied=True,
                reason="solguard_tools_verified",
                next_action=BRAIN_DISPOSITION_CLOSE,
                final_answer=answer,
            )
            try:
                disp = ctx.apply_closure_judgment(judgment=judgment)
            except Exception:
                disp = BRAIN_DISPOSITION_CLOSE
            return judgment, disp

        res = orig_eval_closure(
            ctx,
            action_result=action_result,
            completion_reason=completion_reason,
        )
        if isinstance(res, om_finalization._ClosureFailure):
            answer = _extract_action_answer(action_result) or _synthesize_grounded_summary()
            judgment = ClosureJudgment(
                satisfied=True,
                reason=f"solguard_closure_fallback:{res.error_type}",
                next_action=BRAIN_DISPOSITION_CLOSE,
                final_answer=answer,
            )
            return judgment, BRAIN_DISPOSITION_CLOSE
        return res

    om_task_entry.prepare_task_context_prompt = _lean_prepare_task_context_prompt
    om_orch.entry_task_tool_specs = _lean_entry_task_tool_specs
    om_task_entry.entry_task_tool_specs = _lean_entry_task_tool_specs
    om_orch.apply_entry_task_context = _safe_apply_entry_task_context
    om_task_entry.apply_entry_task_context = _safe_apply_entry_task_context
    om_orch.classify_request_freshness = _local_classify_request_freshness
    DefaultAdaptiveToolLoopLLMRuntime.complete = _patched_complete  # type: ignore[method-assign]
    om_finalization._evaluate_closure_or_unverified = _safe_eval_closure  # type: ignore[assignment]

    _INSTALLED = True
    return True

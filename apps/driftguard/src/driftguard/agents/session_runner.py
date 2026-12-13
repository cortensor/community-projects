"""Session execution helper handling streaming deltas and interactive policy resume."""

from __future__ import annotations

from typing import Any, Callable


def _default_confirm(prompt_text: str) -> bool:
    answer = input(f"\n[Approval Required]\n{prompt_text}\nProceed? [y/N]: ")
    return answer.strip().lower() in {"y", "yes"}


def run_with_interactive_approval(
    agent: Any,
    prompt: str,
    *,
    session_id: str | None = None,
    approval_callback: Any = None,
    on_delta: Callable[[object], None] | None = None,
    resume: bool = False,
    timeout_seconds: float | None = None,
    confirm_fn: Callable[[str], bool] | None = None,
) -> Any:
    """Execute one Agent turn, streaming deltas and handling policy_confirmation_prompt."""
    run_kwargs: dict[str, Any] = {
        "session_id": session_id,
        "approval_callback": approval_callback,
        "timeout_seconds": timeout_seconds,
        "resume": resume,
    }
    if on_delta is not None and hasattr(agent, "run_stream"):
        result = agent.run_stream(prompt, on_delta=on_delta, **run_kwargs)
    else:
        result = agent.run(prompt, **run_kwargs)

    metadata = getattr(result, "metadata", {}) or {}
    if metadata.get("respond_kind") != "policy_confirmation_prompt":
        return result

    decider = confirm_fn or _default_confirm
    approved = decider(str(getattr(result, "text", "") or ""))
    reply = "yes" if approved else "no"
    return agent.run(reply, thread_id=getattr(result, "thread_id", None))

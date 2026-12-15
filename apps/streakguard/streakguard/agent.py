"""OpenMinion wiring for StreakGuard.

Division of labour, enforced by construction:
- deterministic tools compute every date, streak, and point total;
- the model reads the tool output and explains what to do next;
- the only write tool is approval-gated by OpenMinion's action policy.
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

from openminion import Agent, ProviderError, TurnTimeoutError, tool

from .core import analyze_all, load_checkins, load_configs

INSTRUCTIONS = (
    "You are StreakGuard. You audit daily check-in streaks. "
    "Always call analyze_streaks first and base every number you mention "
    "on its output; never compute dates or streaks yourself. "
    "Answer with: one verdict line per project (safe, at_risk, broken, "
    "or no_data), the single most urgent action, and hours until reset "
    "for any at-risk project. Keep it under 180 words."
)


def make_tools(config_path: str, log_path: str, now_iso: str | None = None):
    """Build run-scoped tools bound to one config/log pair."""

    @tool(min_scope="READ_ONLY", idempotent=True)
    def analyze_streaks() -> str:
        """Return the deterministic streak-risk report as JSON."""
        configs = load_configs(config_path)
        checkins = load_checkins(log_path)
        now = None
        if now_iso:
            now = datetime.fromisoformat(now_iso.replace("Z", "+00:00"))
            if now.tzinfo is None:
                now = now.replace(tzinfo=timezone.utc)
        return json.dumps(analyze_all(configs, checkins, now), indent=2)

    @tool(min_scope="WRITE_SAFE", dangerous=True)
    def save_report(path: str, content: str) -> str:
        """Save the streak report to a local file. Requires approval."""
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"saved {len(content)} chars to {target}"

    return analyze_streaks, save_report


def run_agent(
    config_path: str,
    log_path: str,
    *,
    config_file: str | None = None,
    model: str | None = None,
    session_id: str = "streakguard-demo",
    save_to: str | None = None,
    approve: bool | None = None,
    now_iso: str | None = None,
    timeout_seconds: float = 300,
) -> dict:
    analyze_streaks, save_report = make_tools(config_path, log_path, now_iso)
    tools = [analyze_streaks] + ([save_report] if save_to else [])
    forced = ["analyze_streaks"]

    approvals: list[dict] = []

    def approval_callback(tool_name, tool_args, call_id) -> bool:
        decision = bool(approve)
        approvals.append({
            "tool": tool_name,
            "args_preview": str(tool_args)[:200],
            "approved": decision,
        })
        print(f"[approval] {tool_name} -> "
              f"{'APPROVED' if decision else 'DENIED'}")
        return decision

    prompt = "Audit my check-in streaks now."
    if save_to:
        prompt += (f" Then save a short markdown report to {save_to} "
                   f"using save_report.")

    kwargs: dict = {}
    if config_file:
        kwargs["config_path"] = config_file
    if model:
        kwargs["model"] = model

    try:
        with Agent(
            instructions=INSTRUCTIONS,
            tools=tools,
            forced_tools=forced,
            session_id=session_id,
            **kwargs,
        ) as agent:
            result = agent.run(
                prompt,
                timeout_seconds=timeout_seconds,
                approval_callback=approval_callback,
            )
    except ProviderError as exc:
        return {"ok": False, "error": f"provider failed: {exc.code}: "
                                      f"{exc.message}"}
    except TurnTimeoutError as exc:
        return {"ok": False, "error": f"turn timed out: {exc}"}

    return {
        "ok": True,
        "text": result.text,
        "session_id": result.session_id,
        "approvals": approvals,
    }

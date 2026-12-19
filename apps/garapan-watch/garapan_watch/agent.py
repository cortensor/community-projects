"""OpenMinion SDK layer.

The deterministic pipeline (collect -> detect -> render) is exposed to a
real model as run-scoped, read-only tools. The model narrates the brief and
prioritizes anomalies; it cannot change the numbers, and it has no tool
that posts, signs, or spends. Human approval stays in brief.approval_gate.
"""
from __future__ import annotations

import json
from pathlib import Path

from .anomalies import detect
from .collectors import ProjectStatus, collect_all

_STATE: dict = {"statuses": [], "anomalies": []}


def _tools():
    from openminion import tool

    @tool(min_scope="READ_ONLY", idempotent=True)
    def collect_status() -> str:
        """Return the collected testnet project status snapshot as JSON."""
        return json.dumps([s.to_dict() for s in _STATE["statuses"]])

    @tool(min_scope="READ_ONLY", idempotent=True)
    def detect_anomalies() -> str:
        """Return anomaly flags detected by deterministic rules as JSON."""
        return json.dumps([a.to_dict() for a in _STATE["anomalies"]])

    return [collect_status, detect_anomalies]


def narrate_with_openminion(statuses: list[ProjectStatus], anomalies,
                            session_id: str = "garapan-watch-daily",
                            timeout_seconds: float = 180) -> str:
    """Run one real model-backed OpenMinion turn; return its narration."""
    from openminion import Agent, ProviderError, TurnTimeoutError

    _STATE["statuses"], _STATE["anomalies"] = statuses, anomalies
    instructions = (
        "You are Garapan Watch, a monitoring agent for daily testnet "
        "operations. Call collect_status and detect_anomalies. Then write a "
        "short brief summary of that snapshot (max 6 sentences): what ran fine, which "
        "anomalies need attention first and why, and one suggested next "
        "action. Use only numbers returned by the tools. Never invent "
        "metrics. End with: 'Draft only - awaiting human approval.'")
    try:
        with Agent(instructions=instructions, tools=_tools(),
                   forced_tools=["collect_status", "detect_anomalies"],
                   session_id=session_id) as agent:
            result = agent.run("Summarize the collected status snapshot.",
                               timeout_seconds=timeout_seconds)
            return result.text
    except ProviderError as exc:
        raise RuntimeError(f"provider failed: {exc.code}: {exc.message}") from exc
    except TurnTimeoutError as exc:
        raise RuntimeError(f"turn timed out: {exc}") from exc
    finally:
        _STATE["statuses"], _STATE["anomalies"] = [], []


def run_pipeline(date: str, sample_dir: Path | None = None,
                 proof_dir: Path | None = None,
                 cardinal_log: Path | None = None,
                 polyester_runs: Path | None = None,
                 previous: list[ProjectStatus] | None = None):
    statuses = collect_all(date, proof_dir=proof_dir,
                           cardinal_log=cardinal_log,
                           polyester_runs=polyester_runs,
                           sample_dir=sample_dir)
    anomalies = detect(statuses, previous, brief_date=date)
    return statuses, anomalies

"""The FlakeScope OpenMinion agent: plans a probe, runs it, and explains the result."""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Literal

from openminion import Agent, tool
from pydantic import BaseModel, Field

from . import catalog, probe


class Finding(BaseModel):
    symptom: str
    runs: list[int]
    user_visible: bool
    known_issue: str = ""
    explanation: str
    next_step: str


class ProbeReport(BaseModel):
    verdict: Literal["stable", "flaky", "broken"]
    headline: str = Field(max_length=200)
    findings: list[Finding]
    next_steps: list[str]


@dataclass
class ProbeSession:
    """What the tools share for one probe; set up by the CLI before the run."""

    target: Path
    config: Path
    out_dir: Path
    max_runs: int
    python: str
    trials: list[probe.Trial] = field(default_factory=list)


SESSION: ProbeSession | None = None


def _session() -> ProbeSession:
    if SESSION is None:
        raise RuntimeError("FlakeScope session is not configured")
    return SESSION


@tool
def run_probe(runs: int) -> str:
    """Run the target agent script `runs` times, each in a fresh data root, and
    return the deterministic summary: user-visible failures and symptom clusters.
    Spends model tokens, so it needs approval."""
    session = _session()
    runs = max(1, min(int(runs), session.max_runs))
    session.trials = probe.run_trials(
        session.target, session.config, runs, session.out_dir, python=session.python
    )
    probe.save(session.trials, session.out_dir / "trials.json")
    return json.dumps(probe.summarize(session.trials))


@tool(min_scope="READ_ONLY", idempotent=True)
def inspect_symptom(symptom: str) -> str:
    """Return the evidence behind one symptom: affected runs, their replies,
    telemetry event counts and field-level validation facts."""
    session = _session()
    evidence = [
        {
            "run": t.index,
            "reply": t.reply[-200:],
            "events": t.events,
            "invalid_facts": [f for f in t.facts if not f.get("valid", True)],
        }
        for t in session.trials
        if symptom in t.symptoms
    ]
    return json.dumps({"symptom": symptom, "evidence": evidence})


@tool(min_scope="READ_ONLY", idempotent=True)
def known_issue(symptom: str) -> str:
    """Look up whether a symptom matches a known OpenMinion issue and what it means."""
    return json.dumps(catalog.lookup(symptom))


INSTRUCTIONS = """You are FlakeScope, a reliability reviewer for OpenMinion agents.
Workflow:
1. Call run_probe once with the requested number of runs.
2. For every symptom cluster in the summary, call known_issue, and call
   inspect_symptom when you need the evidence.
3. Reply with ONLY a JSON object, no prose and no code fence, matching:
{"verdict": "stable"|"flaky"|"broken",
 "headline": "<one sentence, max 200 chars>",
 "findings": [{"symptom": str, "runs": [int], "user_visible": bool,
   "known_issue": "<issue URL or empty>", "explanation": str, "next_step": str}],
 "next_steps": [str]}
Rules: stable = no symptoms; broken = user-visible failures in at least half the
runs; otherwise flaky. user_visible is true only for timeout, crash,
turn_unverified, task_update_refused, freshness_refusal and
signal_markup_leak. Use only facts from
the tools; never invent run numbers or issue links."""


def build_agent(config_path: str, session_id: str) -> Agent:
    return Agent(
        instructions=INSTRUCTIONS,
        tools=[run_probe, inspect_symptom, known_issue],
        output_type=ProbeReport,
        session_id=session_id,
        config_path=config_path,
    )

"""Run an OpenMinion agent script N times and turn each run into symptoms.

Each run gets its own OPENMINION_DATA_ROOT, so its telemetry DB holds that run
only. Symptoms come from three sources: the process result and reply, the
run's telemetry events (read-only), and the capture facts about tool calls.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import time
from collections import Counter
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

# Reply fragments of OpenMinion's own fallback messages.
REPLY_SIGNS = {
    "turn_unverified": "closure judgment unavailable",
    "task_update_refused": "could not safely update the task conditions",
    "freshness_refusal": "couldn't provide a grounded current",
}
_IDS = re.compile(r"[0-9a-f]{8}-[0-9a-f-]{27,}|[0-9a-f]{32}")
# Runtime signal trailers that must never reach the user-visible reply.
_SIGNAL_TAG = re.compile(
    r"</?(confident_complete|session_work_summary|finalization_status|pending_turn_context"
    r"|meta_rule_preference|workflow_learning|watch_outcome|memory_consolidation"
    r"|delegation_context|delegation_result_summary|task_plan\w*)>"
)


@dataclass
class Trial:
    index: int
    exit_code: int
    seconds: float
    reply: str
    symptoms: list[str] = field(default_factory=list)
    events: dict[str, int] = field(default_factory=dict)
    facts: list[dict[str, Any]] = field(default_factory=list)


def telemetry_events(data_root: Path) -> dict[str, int]:
    """Count warning/error events by type and id-free reason."""
    db_path = data_root / "telemetry" / "telemetry.db"
    if not db_path.exists():
        return {}
    counts: Counter[str] = Counter()
    db = sqlite3.connect(db_path.as_uri() + "?mode=ro", uri=True)
    try:
        rows = db.execute("select event_type, data from events").fetchall()
    finally:
        db.close()
    for event_type, data in rows:
        if event_type == "brain.closure_gate.started":
            counts[event_type] += 1
            continue
        try:
            payload = json.loads(data)
        except (TypeError, ValueError):
            continue
        if payload.get("status") not in {"warning", "error"}:
            continue
        reason = str(payload.get("reason") or payload.get("reason_code") or "")
        reason = _IDS.sub("<id>", reason)
        counts[f"{event_type}|{reason}" if reason else event_type] += 1
    return dict(counts)


def symptoms_for(trial: Trial) -> list[str]:
    found = []
    if trial.exit_code == -1:
        found.append("timeout")
    elif trial.exit_code != 0:
        found.append("crash")
    reply = trial.reply.lower()
    found += [name for name, sign in REPLY_SIGNS.items() if sign in reply]
    if _SIGNAL_TAG.search(trial.reply):
        found.append("signal_markup_leak")
    events = trial.events
    if any(key.startswith("brain.closure_gate.failed") for key in events):
        found.append("closure_gate_failed")
    gates = events.get("brain.closure_gate.started", 0)
    order = sum(
        count
        for key, count in events.items()
        if key.startswith("context.manifest.validation_failed|llm.call.started not found")
    )
    if gates and order >= gates:
        found.append("closure_call_untracked")
    if any(key.startswith("brain.task_context.rejected") for key in events):
        found.append("task_context_rejected")
    for fact in trial.facts:
        if fact.get("kind") == "closure_judgment" and not fact["valid"]:
            for error in fact["errors"]:
                loc = re.sub(r"\.\d+", ".*", error["loc"])
                found.append(f"closure_output_invalid:{loc}:{error['type']}")
        if fact.get("kind") == "task_update" and fact.get("question_quote"):
            if fact.get("operation") == "start":
                found.append("question_quote_on_new_task")
    return sorted(set(found))


def run_trials(
    target: Path,
    config: Path,
    runs: int,
    out_dir: Path,
    *,
    timeout: int = 300,
    python: str = sys.executable,
) -> list[Trial]:
    trials = []
    for index in range(1, runs + 1):
        root = (out_dir / f"trial-{index:02d}").resolve()
        if root.exists():
            shutil.rmtree(root)
        data_root = root / ".openminion"
        data_root.mkdir(parents=True)
        shutil.copy(config, data_root / "agents.json")
        env = {
            **os.environ,
            "OPENMINION_HOME": str(root),
            "OPENMINION_DATA_ROOT": str(data_root),
            "FLAKESCOPE_FACTS": str(root / "llm_facts.jsonl"),
            "PYTHONIOENCODING": "utf-8",
            "PYTHONPATH": os.pathsep.join(
                [str(Path(__file__).resolve().parent.parent), os.environ.get("PYTHONPATH", "")]
            ),
        }
        started = time.monotonic()
        try:
            proc = subprocess.run(
                [python, "-m", "flakescope.capture", str(target.resolve())],
                cwd=root,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
            )
            code, output = proc.returncode, proc.stdout.strip() or proc.stderr.strip()
        except subprocess.TimeoutExpired:
            code, output = -1, "timeout"
        facts_path = root / "llm_facts.jsonl"
        trial = Trial(
            index=index,
            exit_code=code,
            seconds=round(time.monotonic() - started, 1),
            reply=output[-500:],
            events=telemetry_events(data_root),
            facts=[json.loads(line) for line in facts_path.read_text("utf-8").splitlines()]
            if facts_path.exists()
            else [],
        )
        trial.symptoms = symptoms_for(trial)
        trials.append(trial)
    return trials


def summarize(trials: list[Trial]) -> dict[str, Any]:
    """Deterministic roll-up the agent and the report both start from."""
    clusters: dict[str, list[int]] = {}
    for trial in trials:
        for symptom in trial.symptoms:
            clusters.setdefault(symptom, []).append(trial.index)
    visible = {"timeout", "crash", "signal_markup_leak", *REPLY_SIGNS}
    failed_runs = [t.index for t in trials if visible & set(t.symptoms)]
    return {
        "runs": len(trials),
        "user_visible_failures": len(failed_runs),
        "failed_runs": failed_runs,
        "runs_with_internal_symptoms": len([t for t in trials if t.symptoms]),
        "clusters": {name: {"count": len(ids), "runs": ids} for name, ids in sorted(clusters.items())},
        "median_seconds": sorted(t.seconds for t in trials)[len(trials) // 2] if trials else 0,
    }


def save(trials: list[Trial], path: Path) -> None:
    path.write_text(json.dumps([asdict(t) for t in trials], indent=2), encoding="utf-8")

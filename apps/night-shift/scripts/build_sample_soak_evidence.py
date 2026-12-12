"""Assemble runs/sample-soak evidence: staged verifier test, fault drills, forced-kill recovery."""

from __future__ import annotations

import json
import os
import shutil
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from openminion import APIRuntime

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from night_shift.agent import verify_morning_report_with_subagent
from night_shift.config import NightShiftConfig
from night_shift.endurance import JsonlRunLogger, replay_run_logs, run_fault_injection_suite
from night_shift.grounding import verify_report_grounding
from night_shift.storage import get_latest_metrics, init_db


def main() -> int:
    cfg = NightShiftConfig.from_env(root=ROOT).with_provider("openrouter")
    init_db(cfg.db_path)

    sample_dir = cfg.runs_dir / "sample-soak"
    sample_dir.mkdir(parents=True, exist_ok=True)

    # 1. Staged verifier subagent test (deliberately ungrounded draft)
    latest = get_latest_metrics(cfg.db_path)
    flat_metrics = {k: float(v["value"]) for k, v in latest.items()}
    ungrounded_draft = (
        "Cortensor Night Shift — 2026-12-02\n"
        "- Active nodes surged to 450 online with 99.8% uptime.\n"
        "- Portal latency improved 40% overnight.\n"
        "What changed since yesterday: Baseline day.\n"
        "Incidents: No incidents."
    )
    bad_grounding = verify_report_grounding(ungrounded_draft, flat_metrics)
    cfg_path = cfg.write_openminion_config(home_root=ROOT)
    rt = APIRuntime.from_config_path(str(cfg_path), home_root=ROOT)
    try:
        verifier_res = verify_morning_report_with_subagent(
            ungrounded_draft,
            flat_metrics=flat_metrics,
            baselines_summary={},
            extra_values=[],
            runtime=rt,
            session_id=f"verifier-demo-{int(time.time())}",
            grounding=bad_grounding,
        )
    finally:
        rt.close()

    verifier_payload = {
        **verifier_res.__dict__,
        "test_type": "staged_ungrounded_draft_test",
        "note": "Staged test feeding a deliberately ungrounded draft to confirm the verifier rejects fabricated numbers. Slot reserved for any real occurrence from the multi-day host run.",
        "real_run_occurrence": None,
    }
    (sample_dir / "verifier_correction_example.json").write_text(
        json.dumps(verifier_payload, indent=2), encoding="utf-8"
    )

    # 2. Fault drills summary for sample-soak (isolated temp db)
    fault_db = cfg.runs_dir / "tmp_faults.db"
    fault_run = cfg.runs_dir / "tmp_faults_run"
    if fault_db.exists():
        fault_db.unlink()
    if fault_run.exists():
        shutil.rmtree(fault_run, ignore_errors=True)
    faults = run_fault_injection_suite(cfg, run_dir=fault_run, db_path=fault_db)
    (sample_dir / "faults_summary.json").write_text(
        json.dumps(faults, indent=2), encoding="utf-8"
    )
    fault_db.unlink(missing_ok=True)
    shutil.rmtree(fault_run, ignore_errors=True)

    # 3. Copy real morning report + trimmed real live events from runs/2026-12-02 & openrouter-20-turns
    or_rep = cfg.runs_dir / "openrouter-20-turns" / "morning_report.md"
    if or_rep.is_file():
        shutil.copy2(or_rep, sample_dir / "morning_report.md")
    or_turns = cfg.runs_dir / "openrouter-20-turns" / "turns_20.jsonl"
    if or_turns.is_file():
        shutil.copy2(or_turns, sample_dir / "openrouter_20_turns.jsonl")

    ev_out: list[str] = []
    live_events = cfg.runs_dir / "2026-12-02" / "events.jsonl"
    if live_events.is_file():
        lines = [l for l in live_events.read_text(encoding="utf-8").splitlines() if l.strip()]
        ev_out.extend(lines[:60])  # representative slice of ~37-minute live soak
    if ev_out:
        (sample_dir / "events.jsonl").write_text("\n".join(ev_out) + "\n", encoding="utf-8")

    # Append verifier event into sample-soak events so replay summarizes it cleanly
    logger = JsonlRunLogger(cfg.runs_dir, run_date="sample-soak", auto_rotate=False)
    logger.log(
        "verifier",
        {
            "verdict": verifier_res.verdict,
            "corrected": verifier_res.corrected,
            "reason": verifier_res.reason,
        },
    )

    # 4. Forced process kill + restart resume drill on Windows
    drill_root = cfg.runs_dir / "tmp_kill_drill"
    if drill_root.exists():
        shutil.rmtree(drill_root, ignore_errors=True)
    drill_root.mkdir(parents=True, exist_ok=True)
    exe = str(ROOT / ".venv" / "Scripts" / "night-shift.exe")
    t_kill_start = time.perf_counter()
    proc = subprocess.Popen(
        [exe, "--root", str(drill_root), "supervise", "--duration-minutes", "10", "--collect-interval", "30", "--diag-interval", "9999"],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    # Wait until first heartbeat & supervisor_state.json appear cleanly
    hb_file = drill_root / "runs" / "heartbeat.json"
    state_file = drill_root / "runs" / "supervisor_state.json"
    for _ in range(60):
        if hb_file.is_file() and state_file.is_file():
            break
        time.sleep(0.5)
    before_state = json.loads(state_file.read_text(encoding="utf-8")) if state_file.is_file() else {}
    proc.kill()
    proc.wait(timeout=10)
    # Restart after crash -> verify cycle counter resumes from before_state
    res2 = subprocess.run(
        [exe, "--root", str(drill_root), "supervise", "--max-cycles", "1", "--collect-interval", "0", "--diag-interval", "9999"],
        capture_output=True, text=True, timeout=60,
    )
    after_state = json.loads(state_file.read_text(encoding="utf-8")) if state_file.is_file() else {}
    kill_summary = {
        "killed_pid": proc.pid,
        "cycles_before_kill": before_state.get("total_cycles", 0),
        "cycles_after_resume": after_state.get("total_cycles", 0),
        "resume_returncode": res2.returncode,
        "elapsed_seconds": round(time.perf_counter() - t_kill_start, 2),
        "recovered": res2.returncode == 0 and int(after_state.get("total_cycles", 0)) > int(before_state.get("total_cycles", 0)),
    }
    (sample_dir / "forced_kill_resume.json").write_text(json.dumps(kill_summary, indent=2), encoding="utf-8")
    shutil.rmtree(drill_root, ignore_errors=True)

    replay_summary = replay_run_logs(sample_dir, db_path=cfg.db_path)
    print(json.dumps({"verifier": verifier_res.__dict__, "kill_drill": kill_summary, "replay": replay_summary}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

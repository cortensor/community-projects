# Sample Soak Archive (`runs/sample-soak/`)

This folder holds a real, bounded local soak archive from `2026-12-02` (the unattended run lives on the always-on VM):

- **`events.jsonl`** (61 events): 53 live collector runs (~37 minutes of active 5-minute collection cycles from `2026-12-02T18:04:44Z` to `18:41:07Z`), 3 hourly health snapshots, 1 grounded report event, and 1 staged verifier check logged at `20:42:42Z`.
- **`summary.json`**: Output of `night-shift replay runs/sample-soak` (`53` OK, `0` failed, `p50=684.09 ms`, `p95=964.53 ms`, peak RSS `144.91 MB`, `drifts: []`).
- **`morning_report.md`**: Grounded morning report generated from live telemetry (`scripts/run_openrouter_20_turns.py` via OpenRouter Gemini 2.5 Flash-Lite).
- **`faults_summary.json`**: Output of all 6 fault-injection drills (`6/6` recovered).
- **`forced_kill_resume.json`**: Real forced process kill (`PID 25560`) and supervisor state resume (`cycles_before_kill: 1 -> cycles_after_resume: 2`, `recovered: true`).
- **`verifier_correction_example.json`**: Staged test feeding a deliberately ungrounded draft (`450` active nodes, `99.8%` uptime, `40%` latency drop) to confirm that the grounding check and the verifier subagent both reject it (run again on 16 Dec 2026 with the current code). Real morning reports with their verifier verdicts are in `runs/vm-morning-reports/`.

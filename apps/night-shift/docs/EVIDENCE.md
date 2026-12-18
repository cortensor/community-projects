# Evidence & Reliability Matrix (`docs/EVIDENCE.md`)

Every claim in `README.md` and `docs/FIELD-REPORT.md` maps directly to a committed file, reproducible CLI command, or automated test in this repository.

## 1. Claim -> Evidence Index

| Claim | Source / Code | Proof Artifact / Command |
| --- | --- | --- |
| Live telemetry from Explorer, Dashboard backend, Portal `/health` | `src/night_shift/collectors.py` | `fixtures/*.json`, `night-shift collect` |
| Phone-friendly Telegram morning report (`7-9` lines: title, metrics, yesterday diff, incidents) | `src/night_shift/agent.py` | `docs/sample-report.md`, `tests/test_reliability_deep.py::test_phone_report_format_and_telegram_splitting` |
| Real OpenRouter Gemini 2.5 Flash-Lite 20-turn execution | `scripts/run_openrouter_20_turns.py` | `runs/openrouter-20-turns/` (16 Dec, `openminion` 0.1.26), `runs/sample-soak/openrouter_20_turns.jsonl` (2 Dec), `tests/test_scripts_import.py` |
| Dual verification (SQLite numeric check + PyClaw Verifier subagent; staged wrong draft and real mornings) | `src/night_shift/grounding.py`, `src/night_shift/agent.py` | `runs/sample-soak/verifier_correction_example.json`, `runs/vm-morning-reports/`, `tests/test_reliability_deep.py::test_verifier_subagent_corrects_and_blocks_and_portal_compares` |
| Multi-provider fallback chain + Portal side-by-side comparison | `src/night_shift/config.py`, `src/night_shift/agent.py` | `tests/test_watch_and_matrix.py::test_config_priority_fallback_chain_and_trust_probe`, `tests/test_watch_and_matrix.py::test_fallback_chain_switches_when_primary_provider_fails` |
| Anomaly detection + `Handoff` + TTL approval gate + OpenMinion durable approval events | `src/night_shift/incidents.py`, `src/night_shift/openminion_ops.py` | `tests/test_incidents.py`, `tests/test_openminion_lifecycle.py::test_durable_approval_and_kill_switch_audit_survive_restart` |
| OpenMinion session timeline excerpt (`What the agent did last night`) | `src/night_shift/openminion_ops.py`, `src/night_shift/status_page.py` | `fixtures/session_timeline_sample.json`, `openminion sessions timeline --json`, `tests/test_openminion_lifecycle.py` |
| Daily `memctl consolidate` cycle with memory size & count deltas | `src/night_shift/openminion_ops.py`, `src/night_shift/endurance.py` | `night-shift consolidate-memory --session-id ...`, `tests/test_openminion_lifecycle.py::test_daily_memory_consolidation_and_supervisor_summary` |
| 6 fault-injection drills (incl. `kill_switch` audit & pending approval across restart) | `src/night_shift/endurance.py` | `night-shift fault-inject`, `runs/sample-soak/faults_summary.json`, Section 3 below |
| Sample soak archive (`61` events, `~37` min active collection, forced kill + resume) | `src/night_shift/endurance.py`, `deploy/` | `runs/sample-soak/summary.json`, `runs/sample-soak/forced_kill_resume.json`, `night-shift replay runs/sample-soak` |
| 7-day Linux VM supervisor (`MemoryMax=700M`, daily rotation, disk pruning, backoff, heartbeat, resume) | `src/night_shift/endurance.py`, `deploy/` | `deploy/night-shift.service`, `deploy/setup-vm.sh`, `tests/test_reliability_deep.py::test_supervisor_recovers_after_simulated_network_drop` |
| Per-node operator watch (`/watch`, `/unwatch`, `/status`), `/ask` answered from stored records only, and 10 s Telegram command polling | `src/night_shift/watch.py`, `src/night_shift/agent.py`, `src/night_shift/endurance.py` | `docs/SOURCES.md`, `tests/test_watch_and_matrix.py`, `tests/test_p0_p1_upgrades.py` |
| Public status page, republished hourly from the VM (https://bck-stack.github.io/night-shift/status/) | `src/night_shift/status_page.py`, `deploy/publish-status.sh` | `night-shift status-page --out docs/status`, `gh-pages` branch |
| Cortensor Corgent/Bardiel trust-layer availability check | `src/night_shift/agent.py::probe_cortensor_trust_layer` | `night-shift trust-probe` |
| Automated unit/integration tests in CI (`openminion==0.1.26`) | `.github/workflows/ci.yml`, `tests/*.py` | `pytest -v` (`253 passed`) |

## 2. Error, Incomplete Work, and Unexpected Result Handling

| Failure Scenario | Runtime Behavior | Verified Test & Log Excerpt |
| --- | --- | --- |
| **Partial collector failure** (e.g. Explorer down, Dashboard up) | `_run_single` catches HTTP >= 400 and `httpx.HTTPError`, logs `ok=false` snapshot to SQLite, and continues remaining collectors. Multi-collector (`>=2`) outage triggers an `AnomalySignal`. | `tests/test_collectors.py::test_collectors_isolate_malformed_and_http_errors`, `events.jsonl` (`"event_type": "collect", "ok": false, "error": "http_502"`) |
| **Model timeout or outage mid-report** | `generate_morning_report(..., use_fallback_chain=True)` records failure telemetry (`timeout`/`error`), cycles to the backup provider (`openrouter` fallback -> `ollama` -> deterministic grounded formatter), and never crashes the supervisor loop. | `tests/test_watch_and_matrix.py::test_fallback_chain_switches_when_primary_provider_fails`, `fault_injection` (`model_endpoint_outage` recovered in 3 attempts) |
| **Approval never answered or raises callback exception** | Pending incident notes carry an explicit UTC `expires_at`; past deadline `expire_stale_incidents` transitions status to `expired` with `published=false`. Exceptions inside `approval_callback` transition cleanly to `rejected`. | `tests/test_incidents.py::test_incident_expiry_blocks_publication`, `tests/test_reliability_deep.py::test_approval_gate_outcomes` |
| **Upstream JSON schema change or corrupt body** | Collector parsers validate field types explicitly and record `malformed_json` / `parse_error` while preserving last good SQLite metrics and baselines. | `tests/test_reliability_deep.py::test_collector_parsers_reject_schema_drift`, `fault_injection` (`malformed_upstream_json`) |
| **Process kill / network drop during supervisor soak** | Atomic `runs/heartbeat.json` and `runs/supervisor_state.json` preserve cycle counts and last report date; exponential backoff (`5s..300s`) prevents tight error spin and resumes cleanly on recovery. | `tests/test_reliability_deep.py::test_supervisor_recovers_after_simulated_network_drop`, `runs/sample-soak/forced_kill_resume.json` |

## 3. Persisted Kill-Switch Audit & Pending Approval Drill (`openminion==0.1.25`)

Running `night-shift fault-inject --date 2026-12-03-faults` exercises `RuntimeManager.kill_switch(grace_s=0.1)` during `mid_turn_restart` with an active `pending_approval` incident (`approval.requested` canonical event persisted to `.openminion`), tears down the runtime, boots a fresh `APIRuntime`, and verifies both the pending approval (`durable_pending_before_kill: 1`, `durable_pending_after_restart: 1`) and the persisted `ControlPlaneAuditLog` record survive:

```json
{
  "scenario": "mid_turn_restart",
  "recovered": true,
  "details": {
    "resumed_turn_id": "turn-crash-test",
    "pending_approval_id": "inc-20261203071846-fa5287",
    "durable_pending_before_kill": 1,
    "durable_pending_after_restart": 1,
    "kill_switch_audit_count": 1,
    "kill_switch_audit": {
      "audit_event_id": "4e642bce555d49d8865f0d4357c5d7ee",
      "kind": "intervention_issued",
      "actor_ref": "runtime.manager",
      "target_ref": "runtime:manager",
      "timestamp": "2026-12-03T07:18:47.843178+00:00",
      "trace_id": "runtime:manager:kill",
      "session_id": "runtime:manager",
      "policy_ref": "kill_switch",
      "immutable": true,
      "aggregate": true
    }
  }
}
```

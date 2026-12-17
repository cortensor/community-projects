# Live Model Run Evidence (`openminion==0.1.27` + `gemini-2.5-flash`)

This folder holds the sanitized input, runtime stream trace, structured JSON output, approval-gated Markdown report, and persisted `MemoryBundle` from a live LLM-backed run of `RepoTriageSentinel v2.0.0` on unmodified **`openminion==0.1.27`** (PyPI).

## Run Summary

| Field | Observed Value |
| :--- | :--- |
| **Timestamp (UTC)** | `2026-12-17T14:17:20Z` to `2026-12-17T14:17:47Z` (`27s` wall clock) |
| **SDK Version** | `openminion==0.1.27` (`runtime_mode="brain"`, `brain_bridge_active=true`) |
| **Provider / Model** | `gemini` (`gemini-2.5-flash` via OpenAI-compatible endpoint `https://generativelanguage.googleapis.com/v1beta/openai/`) |
| **Live LLM Requests** | `20` sequential `HTTP 200 OK` calls across 3 OpenMinion agents |
| **Target Audited** | Clean local git clone of `openminion-repo-sentinel` (`/tmp/openminion-repo-sentinel`) |
| **Run / Session ID** | `run_id=62dd14c9bd1242b7b2d76da18086ba5c` · `session_id=e05e09be22f747779a586df8a2b0f3fc` |
| **Stream Events** | `56` live `run_stream()` events (`PhaseStatus`, `budget_event`, `tool_started`, `tool_completed`) |
| **Tools Executed** | `inspect_git_repo`, `scan_secret_leaks`, `check_release_readiness`, `transfer_to_security_specialist` (Handoff), `write_triage_report` (approval-gated) + `summarize_recent_changes` (`release_brief_writer` subagent `subagent-26b7186817d9`) |
| **Approvals Fired** | `0` prompts for all 3 `READ_ONLY` tools; explicit `approval_callback` approvals for `transfer_to_security_specialist` and `write_triage_report` |
| **Verdict** | `release_ready=true`, `risk_level="LOW"`, `security_specialist_verdict="CLEAR"`, `0` secret leaks, `0` checklist gaps |

## Sanitized Command Used

No credentials or private paths are stored in this repository. The API key was injected purely via the process environment at runtime:

```bash
export GEMINI_API_KEY="<REDACTED>"
repo-sentinel /tmp/openminion-repo-sentinel \
  --provider gemini \
  --model gemini-2.5-flash \
  --state-dir /tmp/sentinel-live-state \
  --report-out /tmp/openminion-repo-sentinel/triage-report.md \
  --auto-approve \
  --stream
```

## Archived Artifacts

- [`triage_output.json`](./triage_output.json): Full typed `ReleaseTriageReport` JSON, `ReleaseBrief` subagent synthesis, approval log, and runtime diagnostics (`openminion_version="0.1.27"`, `builtin_tool_count=106`, `stream_events_count=56`).
- [`triage_report.md`](./triage_report.md): 758-byte Markdown audit report written by the `dangerous=True` `write_triage_report` tool after policy approval and `scoped_write_root()` path-containment verification.
- [`triage_memory_bundle.json`](./triage_memory_bundle.json): Persisted `memory_bundle.v1` snapshot written by `openminion.modules.memory.portability.save_bundle()`.
- [`stream_trace.txt`](./stream_trace.txt): Sanitized `run_stream()` event sequence and `HTTP 200 OK` request timestamps from `generativelanguage.googleapis.com`.

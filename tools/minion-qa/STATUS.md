# Project Status — MinionQA

**Maintainer:** DriftWork (`@driftwork-dev`)  
**Current Version:** v0.1.0  
**Status:** Active

## Current State

- Core OpenMinion 0.1.26 `@tool` inspection layer (`qa_inspect_manifest`, `qa_scan_secrets`, `qa_probe_provider`, `qa_compare_history`, `qa_execute_tests`) implemented and verified.
- Dual SDK execution surfaces implemented:
  - High-level `openminion.Agent` with `output_type=QAReport`, `forced_tools`, `run_stream()`, and `approval_callback`.
  - Low-level `openminion.api.APIRuntime.submit_turn()` with `handle.stream(timeout_s=...)`, `chunk.kind == "approval"` interactive policy resolution (`allow_once` / `deny`), and explicit `runtime.close()`.
- Application-owned SQLite ledger (`QALedger`) links `request_id` to `openminion_session_id`, `openminion_trace_id`, and `openminion_run_id` for cross-run regression tracking.
- End-to-end tests verified with both offline unit/runtime tests and live model execution (`gemini-3.1-flash-lite` via OpenAI-compatible proxy).

## Known Findings (OpenMinion 0.1.26)

See [`docs/SDK_FINDINGS.md`](docs/SDK_FINDINGS.md) for verified OpenMinion 0.1.26 runtime behaviors and workarounds discovered while building MinionQA.

## Next Steps

- Add SARIF export format for GitHub Actions release-gate annotations.
- Add multi-target batch audit mode for Cortensor `community-projects` PR reviews.

# Release Notes

## v0.1.0 (2026-12-16)

Initial release for Cortensor Hackathon #5 (OpenMinion 0.1).

### Highlights
- Grounded commitment extraction (`Agent(output_type=Changeset)`) with deterministic verbatim-quote and date-token checks.
- Event-sourced SQLite ledger (`BEGIN IMMEDIATE`, SHA-256 idempotency) powering a deterministic `--as-of` board (`CONFLICT`, `OVERDUE`, `MOVED`, `SILENT`).
- Approval-gated `@tool(dangerous=True) write_nudge` restricted to `outbox/`, plus `APIRuntime.submit_turn` streaming Q&A.
- Isolated `MemoryMirror` with automatic ledger-rebuild fallback when upstream SQLite bundle import hits `IntegrityError` on superseded records.
- Three-layer attribution (`consistent`, `store_divergent`, `context_missing`, `model_divergent`) inspecting `AgentRunResult.metadata` memory telemetry.
- Documented 4 upstream findings (verified on `0.1.27` and `dev` `9240d6d`) with 2 tested fix patches and strict `xfail` regression tests.

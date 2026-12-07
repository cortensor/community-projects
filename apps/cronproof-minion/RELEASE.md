# Release Notes

## v0.1.0 — Cortensor Hackathon #5 Initial Release (2026-12-07)

### Highlights
- **Scheduled Verifiable Watchdog (`CronScheduler` + SQLite `TaskManager`):** Runs deterministic monitoring turns with typed `CronError(retryable=True)` retry backoff for transient HTTP `429`/`5xx` outages.
- **Native OpenMinion `tools.fetch` Probing (`HEAD` + `GET`):** Safely catches upstream OpenMinion `#1025` `ValueError` on proxy-merged duplicate `Content-Length` headers without aborting `GET` observation.
- **ProofCron Deterministic Invariants & Signed Receipt Ledger:** Computes pre-run SHA-256 commitments, evaluates 7 invariants (catching silent `HTTP 200` `text/plain "OK"`, empty `{}`, missing keys, and stale timestamps), and appends hash-chained HMAC-SHA256 receipts verifiable offline via `cronproof-minion verify-ledger`.
- **Multi-Agent `MonitorAgent -> Handoff -> TriageAgent(output_type=IncidentVerdict)`:** Produces strict Pydantic incident verdicts across `cortensor`, `cortensor-portal`, `github-models`, `openai`, `$0` `pollinations`, and deterministic offline `mock` providers.
- **TraceVault Bidirectional Grounding Auditor:** Verifies `0` dropped boundary facts and `0` ungrounded health claims, fabricated HTTP statuses, or forged receipt digests.
- **Upstream Contributions:** Filed 3 deduplicated, minimally reproducible OpenMinion 0.1.25 bug reports (`#1025`, `#1026`, `#1027`).

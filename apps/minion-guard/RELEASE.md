# Release History

## v0.1.0 (2026-12-13)
- Initial Cortensor Hackathon #5 release built natively on `openminion==0.1.26`.
- Added 5 `@openminion.tool` domain tools spanning `READ_ONLY` and `WRITE_SAFE` approval tiers.
- Added `ApprovalGate` with denial/approval audit ledger and `verify-approval` verification workflow.
- Added persistent session multi-turn resume, `MemoryBundle` portability export/import check, and `doctor` diagnostics CLI.
- Added deterministic pytest suite (`tests/`), synthetic fixture workspace (`fixtures/sample_cortensor_app/`), and `openminion==0.1.26` SDK bug probes (`probes/`).

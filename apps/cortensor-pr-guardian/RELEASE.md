# Release Notes — Cortensor PR Guardian

## v0.1.0 (2026-12-05)
- Initial release for **Cortensor Hackathon #5** (`openminion==0.1.25`, MIT License).
- Implemented 5 OpenMinion `@tool` functions (4 `READ_ONLY` audit tools + 1 approval-gated Markdown report writer).
- Added `APIRuntime` + `Agent` orchestration with `session_id`, `MemoryBundle`, `approval_callback`, `ProviderError`/`TurnTimeoutError` handling, and runtime diagnostics.
- Added 7 deterministic offline `pytest` tests verifying tool logic and end-to-end `echo` runtime execution on Windows + Python 3.12.
- Documented first-hand SDK evaluation in `BUILDING_BLOCKS_TESTED.md` and `WHAT_WE_LEARNED.md`.

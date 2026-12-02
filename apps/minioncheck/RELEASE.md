# Release History

## v0.1.0 (2026-12-02)
- Initial release for **Cortensor Hackathon #5**.
- Added 4 read-only `@tool` functions (`scan_repository_structure`, `check_secret_hygiene`, `check_submission_checklist`, `run_pytest_suite`).
- Added `Agent.run_stream` progress callbacks, Pydantic `TriageReport` validation, durable `session_id` follow-up (`minioncheck ask`), and optional `--deep` `subagent()` security review.
- Added 6 unit tests, 61s 720p demo video (`demo/minioncheck_demo.mp4`), and live-run evidence (`examples/live-run/`).

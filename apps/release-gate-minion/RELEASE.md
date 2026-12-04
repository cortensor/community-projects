# Release Notes

## v0.1.0 — 2026-12-04
- Initial release of **ReleaseGate Minion** for Cortensor Hackathon #5 built on `openminion==0.1.25`.
- Added 4 `@openminion.tool` tools (`inspect_repo_manifest`, `scan_secrets_and_hygiene`, `check_release_docs`, and approval-gated `write_release_brief`).
- Added typed Pydantic `ReleaseVerdict` structured output, `Handoff` peer delegation (`security_reviewer`), multi-turn `session_id`/`thread_id` continuity, streaming `on_delta` event capture, and dual `ollama.json` / `cortensor.json` configs.
- Added 3 realistic sample repositories, `7/7` pytest unit tests, 5 live model-backed run receipts (`runs/`), standalone SDK repros (`repro/`), `BUILDING_BLOCKS_TESTED.md`, `WHAT_WE_LEARNED.md`, and an interactive Web Run Inspector.

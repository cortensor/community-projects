# Project Status - Cortensor PoI Sentinel

**Current Version:** v0.1.0  
**Status:** Active (Cortensor Hackathon #5 Submission Ready)  
**SDK Version:** `openminion==0.1.26`

## Current State

- Core hygiene scanner, PoI multi-endpoint consensus prober, OpenMinion `@tool` suite, primary `Agent`, bounded `subagent` critic, streamed `APIRuntime.submit_turn()`, and `MemoryBundle` export implemented and tested.
- **Verified Live Model Run (`ollama` / `qwen2.5:14b`):** Completed full 3-agent audit (`poi-sentinel` -> `poi-critic` `grounded: true` -> `poi-reporter` approval-gated `poi-audit-report.md` write) in `43.59s` with `openminion==0.1.26`; recorded outputs in `docs/examples/live-ollama-qwen2.5-14b-audit.json` and `docs/examples/live-ollama-qwen2.5-14b-report.md`.
- In-process `MockCortensorRouter` enables deterministic offline CI and dual-endpoint (`/api/v2/completions` + `/v1/chat/completions`) PoI consensus verification.
- Reproducible SDK findings and regressions documented in `PRODUCT_FEEDBACK.md` and `tests/test_sdk_findings_repro.py`.

## Known Limitations

- Cortensor Portal / Router hosted testing requires user-supplied `CORTENSOR_API_KEY` and reachable router URL (Cortensor Portal is optional for Hackathon #5 qualification pending access; live model verification used local Ollama `qwen2.5:14b`).
- On Windows, running `APIRuntime` turns requires local loopback socket access for Python `asyncio.new_event_loop()`.

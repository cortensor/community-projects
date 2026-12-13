# Project Status - Cortensor PoI Sentinel

**Current Version:** v0.1.0  
**Status:** Active (Cortensor Hackathon #5 Submission Ready)  
**SDK Version:** `openminion==0.1.26`

## Current State

- Core hygiene scanner, PoI multi-endpoint consensus prober, OpenMinion `@tool` suite, primary `Agent`, bounded `subagent` critic, streamed `APIRuntime.submit_turn()`, and `MemoryBundle` export implemented and tested.
- In-process `MockCortensorRouter` enables deterministic offline CI and demo verification across `/api/v2/completions` and `/v1/chat/completions`.
- Reproducible SDK findings and regressions documented in `PRODUCT_FEEDBACK.md` and `tests/test_sdk_findings_repro.py`.

## Known Limitations

- Live Cortensor Router / Portal testing requires user-supplied `CORTENSOR_API_KEY` and reachable router URL; offline mode uses `MockCortensorRouter`.
- On Windows, running `APIRuntime` turns requires local loopback socket access for Python `asyncio.new_event_loop()`.

# Release Notes — Cortensor OpenMinion Verifier

## v0.1.0 (2026-12-03)
- Initial release for **Cortensor Hackathon #5**.
- Added OpenMinion `0.1.25` compatible multi-node Proof-of-Inference (PoI) consensus verification agent (`agent/sdk_bridge.py`, `agent/cortensor_client.py`, `agent/scoring.py`, `agent/workflow.py`, `agent/cli.py`).
- Added patched dual-mode Cortensor Portal (`/v1/chat/completions`) and Router (`/api/v2/completions`) URL classifier, concurrent `ThreadPoolExecutor` session fan-out, and live `healthcheck()`.
- Added zero-dependency Web Inspector (`ui/server.py`) with 3 real captured `1280×720` screenshots and a 62-second H.264 walkthrough video.
- Added line-referenced `BUILDING_BLOCKS_TESTED.md` and `WHAT_WE_LEARNED.md` engineering reports.

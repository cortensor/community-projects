# Status

- Version: v0.1.0
- State: working; submitted for Cortensor Hackathon #5.
- Runtime: OpenMinion 0.1.20 + local Ollama qwen2.5:1.5b, zero API keys.
- Tests: 9/9 unit tests pass (`tests/test_brief_radar.py`).
- Known limits: documented openly in `docs/WHAT_WE_LEARNED.md`, including the recorded run's turn-2 verification being narrative-only (tool_calls=0); the code carries the forced-tool verifier pattern.

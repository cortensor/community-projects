# Release Notes – RegimeDesk

## v0.1.0 – 2026-12-08
- Initial release for Cortensor Hackathon #5 (OpenMinion 0.1 Python SDK,
  `openminion==0.1.25`)
- Market-regime research agent: live CoinMarketCap fetch (keyless),
  deterministic 4-signal classification, skeptic subagent challenge,
  approval-gated save, session + JSONL memory of past verdicts
- Offline reproducible model path (scripted OpenAI-compatible endpoint)
  plus live switches for Cortensor Portal, OpenRouter, Z.ai, Ollama
- 51 tests passing (unit + full offline integration)
- SDK building blocks tested in `BUILDING_BLOCKS_TESTED.md`; product
  feedback in `WHAT_WE_LEARNED.md`

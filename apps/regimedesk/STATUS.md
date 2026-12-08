# Project Status – RegimeDesk

**Maintainer:** @swarnnim (Swarnnim Agnihotri)
**Current Version:** v0.1.0
**Status:** Active (Cortensor Hackathon #5 submission)
**Standalone repo:** https://github.com/swarnnim/regimedesk
**DoraHacks Build:** <!-- added at submission -->

---

## ✅ Current State

- Working OpenMinion agent on `openminion==0.1.25`: daily crypto
  market-regime briefing (Risk-On / Neutral / Risk-Off) from live
  keyless CoinMarketCap data
- Three-phase workflow in one session: typed draft → skeptic
  `subagent()` challenge → approval-gated save + final typed briefing
- Deterministic 4-signal classifier (BTC dominance, mcap 24h Δ,
  stablecoin share, top-100 breadth) with published rule table
- Long-term memory: JSONL briefing store; each run states what changed
  versus the previous verdict
- 51 tests passing, including full offline integration runs on the
  real runtime (`tests/test_agent_offline.py`)
- Real live-data sample briefing in `examples/sample-briefing.md`

## 🔧 Next Steps

- Record the demo video with a live-model run (Cortensor Portal or a
  free hosted model) alongside the reproducible offline run
- Add a weekly summary mode (regime persistence over stored briefings)
- Optional: index/ETF-flow signals once a keyless source is verified

## 🐞 Known Issues

- Default model path is a deterministic local scripted endpoint (by
  design, for $0 reproducibility). Live-model runs need a reasonably
  fast model: a local `qwen2.5:3b` on a 1.5-vCPU VM generated ~0.75
  tok/s and timed out inside the runtime's internal calls, so the
  demo's live segment uses a hosted free model (see
  `BUILDING_BLOCKS_TESTED.md` B4/B6)
- CoinMarketCap's keyless rate limit can add 15–60s of backoff to a
  run; the agent reports data-unavailable rather than guessing

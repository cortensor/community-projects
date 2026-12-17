# Project Status - SolGuard Minion

**Maintainer:** @h30h30
**Current Version:** v0.1.0
**Status:** Active

---

## Current State

- End-to-end OpenMinion `0.1.27` agent tested on live Solana tokens (`BONK`, `SOON`) and offline fixtures (`JUP`).
- Verified live `ALLOW` flow (`BONK`: 10/100 LOW, 15/15 grounded, swap link approved) and `BLOCK` flow (`SOON`: 85/100 CRITICAL, 19/19 grounded, swap link denied at policy gate and suppressed in HTML output).
- Verified zero-quota offline testing via `--local-sim --fixture-data` (completes in under 3 seconds, 12/12 grounded).
- Documented 4 reproducible OpenMinion 0.1.27 + Cortensor Portal friction points in `docs/SDK_FINDINGS.md` with an isolated compatibility shim (`solguard/openminion_compat.py`).

## Next Steps

- Re-test stock `--strict-sdk` flow directly against Cortensor Portal once upstream OpenMinion addresses `task_update` schema bloat and `tool_choice` routing on small models.
- Add optional public GeckoTerminal fallback when `COINGECKO_API_KEY` is not set.
- Add watch-list batch auditing across multiple Solana mints.

## Known Issues

- Running stock OpenMinion `0.1.27` (`--strict-sdk`) against Cortensor Portal `gemma4` triggers high latency (~173s) and occasional provider errors due to injected `task_update` schemas and a hidden freshness LLM call (details in `docs/SDK_FINDINGS.md`).
- Newly launched or unindexed Solana tokens missing from CoinGecko Onchain return HTTP 404 on market/holder arms and default to `CAUTION`.

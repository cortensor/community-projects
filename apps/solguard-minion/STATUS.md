# Project Status - SolGuard Minion

**Maintainer:** @h30h30
**Current Version:** v0.1.0
**Status:** Active

---

## Current State

- End-to-end OpenMinion `0.1.27` agent verified on live Solana tokens via OpenRouter (`BONK`: 10/100 LOW / `ALLOW`, 15/15 grounded, swap link approved; `SOON`: 85/100 CRITICAL / `BLOCK`, 19/19 grounded, swap link denied at policy gate and suppressed in HTML).
- Verified clean-clone zero-quota testing via `--local-sim --fixture-data` (completes in under 3 seconds, 12/12 grounded, no pre-existing `.openminion/agents.json` required).
- Tested Cortensor Portal (`gemma4`) across 3 logged runs (`0/3` full pipeline completions: `2/3` HTTP 200 with `Tools: 0`, `1/3` `ProviderError` after 1 tool call) and filed 3 upstream issues on `openminion/openminion`: [#1277](https://github.com/openminion/openminion/issues/1277), [#1278](https://github.com/openminion/openminion/issues/1278), [#1279](https://github.com/openminion/openminion/issues/1279).

## Next Steps

- Re-test stock `--strict-sdk` flow directly against Cortensor Portal once upstream OpenMinion addresses [#1277](https://github.com/openminion/openminion/issues/1277), [#1278](https://github.com/openminion/openminion/issues/1278), and [#1279](https://github.com/openminion/openminion/issues/1279).
- Add optional public GeckoTerminal fallback when `COINGECKO_API_KEY` is not set.
- Add watch-list batch auditing across multiple Solana mints.

## Known Issues

- On Cortensor Portal (`gemma4`), stock OpenMinion `0.1.27` (`--strict-sdk`) hits high latency (`173.46s`), empty tool calls (`Tools: 0`), and occasional `ProviderError` on closure judging (details in `docs/SDK_FINDINGS.md`).
- Newly launched or unindexed Solana tokens missing from CoinGecko Onchain return HTTP 404 on market/holder arms and default to `CAUTION`.

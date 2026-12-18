# Project Status - SolGuard Minion

**Maintainer:** @h30h30
**Current Version:** v0.1.0
**Status:** Active

---

## Current State

- End-to-end OpenMinion `0.1.27` agent verified on live Solana tokens via OpenRouter (`BONK`: 10/100 LOW / `ALLOW`, 15/15 grounded, swap link approved; `SOON`: 85/100 CRITICAL / `BLOCK`, 19/19 grounded, swap link denied at policy gate and suppressed in HTML).
- Verified clean-clone zero-quota testing via `--local-sim --fixture-data` (completes in under 3 seconds, 12/12 grounded, no pre-existing `.openminion/agents.json` required).
- Tested Cortensor Portal (`gemma4`) across 3 logged runs (`0/3` full pipeline completions: `solguard-live-1` stopped on `brain.task_context.rejected` + `67.95s` failed freshness fallback, `solguard-live-2` returned text, and `solguard-live-3` ran `audit_solana_token` then hit `EMPTY_PROVIDER_RESPONSE` at `completion_tokens=768`). Filed upstream issues [#1277](https://github.com/openminion/openminion/issues/1277), [#1278](https://github.com/openminion/openminion/issues/1278), and [#1279](https://github.com/openminion/openminion/issues/1279) with full redacted `telemetry.db` traces.

## Next Steps

- Re-test stock `--strict-sdk` directly on Cortensor Portal as Portal `gemma4` output token limits and structured tool-calling reliability improve.
- Add optional public GeckoTerminal fallback when `COINGECKO_API_KEY` is not set.
- Add watch-list batch auditing across multiple Solana mints.

## Known Issues

- On Cortensor Portal (`gemma4`), `gemma4` did not consistently satisfy OpenMinion `0.1.27` typed entry contracts (`brain.freshness.entry_fallback` / `brain.task_context.rejected`) and hit `EMPTY_PAYLOAD` at `completion_tokens=768` during `act` iteration 2 (full `telemetry.db` traces in `docs/SDK_FINDINGS.md`).
- Newly launched or unindexed Solana tokens missing from CoinGecko Onchain return HTTP 404 on market/holder arms and default to `CAUTION`.

# Release notes: Mintwise

## v0.1.4 (2026-12-11)

- The test scene of the demo video and the test output in the sample now show the fresh test run at v0.1.3 (30 passed). The brief and watch scenes are from the earlier run.
- The README gives the exact test command used for that recording.
- The note printed when a brief falls back to the plain version no longer ends with two periods.

## v0.1.3 (2026-12-11)

- The demo video was re-rendered from the same recorded run with clearer captions, and it is labelled as rendered terminal frames of a real run.
- The sample output keeps the approval prompt and no longer adds command lines or notes.
- If the model cannot be reached, the reason is no longer cut off in the middle of a word, and `token` and `wallet` exit with status 1 when nothing could be checked.
- The watchlist location setting `MINTWISE_WATCHLIST` is documented in the README.
- 30 unit tests.

## v0.1.2 (2026-12-11)

- Input checks for `ask` (no saved brief), `watch` (not a mint address) and `token` (more than 5 addresses) now run before the OpenMinion runtime is built, so they work on a fresh clone with no config file. Previously they needed one, and two tests failed without it.
- New test that runs those checks with no OpenMinion config or home folder.
- Demo video and sample output re-recorded from a v0.1.2 run. 29 unit tests.

## v0.1.1 (2026-12-11)

- Pool age now comes from the oldest of the token's pools sorted by 24h volume, and buys and sells come from the busiest pool. Pools are read in the order of the top-pools list.
- Sell pressure is "not reported" when the busiest pool has fewer than 20 unique traders.
- USDC and USDT skip the market-age and sell-pressure checks, which removes false "young market" and "heavy selling" warnings for them.
- Friendly messages instead of crashes: `ask` with no saved brief, a model timeout or provider error during a follow-up, unreadable source data, a date without a timezone, a holder count that is not a number, and closed input at the approval prompt (treated as no).
- `watch` checks the mint address before starting the model, and `token` accepts at most 5 addresses.
- The grounding check also rejects "not unsafe" wording.
- 28 unit tests.

## v0.1.0 (2026-12-11)

- Token and wallet safety briefs from CoinGecko onchain data and a public Solana RPC, written by an OpenMinion agent on a local model.
- Same plain-language rules as the Secondlook Android app, including "not reported" for any missing signal.
- Address guard, grounding check, one correction turn and a template fallback.
- `watch` adds a token to a local watchlist only after you approve it.
- 16 unit tests. MIT licence.

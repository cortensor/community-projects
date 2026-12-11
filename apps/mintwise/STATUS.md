# Status: Mintwise

**Updated:** 2026-12-11

## Current status
- Works: `mintwise token`, `mintwise wallet`, `mintwise flags`, `mintwise watch` and `mintwise ask`, on `openminion` 0.1.26 with a local 3B model. Runs are recorded in the demo video.
- Tests: 16, no network and no model needed (`pytest`).
- Data: CoinGecko onchain (keyless) and a public Solana RPC, read-only.

## Known issues
- Slow on a CPU: a tool turn takes about 2 to 4 minutes, longer on a busy machine.
- The small model sometimes ignores the brief rules. The checks catch that and fall back to a template brief, which is correct but plain.
- Well-known issuer-controlled tokens such as stablecoins are flagged high risk because the mint and freeze authorities are still set. That is accurate, but it is a rule, not a verdict on the issuer.
- The "oldest top pool" age and the 24h sell share come from the single top pool CoinGecko lists, so a long-established token can show as a "young market" when its top pool is new. Treat those two flags as hints.
- Not tested: Cortensor Portal, Gemma4, the daemon, MCP and delegation.

## Roadmap
- Try a larger local model and Portal for faster, richer briefs.
- Add a stablecoin note to the rule engine.
- Keep the watchlist alerts in step with the Secondlook Android app.

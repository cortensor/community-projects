# Release Notes - SolGuard Minion

## v0.1.0 - 2026-12-17
- Initial release built on `openminion==0.1.27`.
- Added 7-arm live Solana due-diligence collector (CoinGecko Pro Onchain, Solana RPC mint/freeze authority checks, and live Jupiter Swap quote verification).
- Added deterministic rule-based risk engine (`config/risk_rules.yaml`) producing `ALLOW`, `CAUTION`, or `BLOCK` verdicts.
- Added strict numeric grounding verifier (`solguard/verifier.py`) checking LLM-written figures against raw tool outputs.
- Gated `issue_jupiter_swap_link` behind OpenMinion interactive policy approval (`ask` / `allow` / `deny`) using the query-param mint format (`https://jup.ag/swap?sell=...&buy=...`).
- Added standalone dark-mode HTML report renderer with SVG price charts, pool tables, risk cards, and grounding badges.
- Added `--local-sim --fixture-data` zero-quota mode for deterministic testing.
- Added `solguard/openminion_compat.py` shim and `main.py diagnostics` telemetry comparing Cortensor Portal, OpenRouter, and local-sim runs.

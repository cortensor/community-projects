# Release Notes - Market Brief Agent

## v0.1.0 - 2026-12-13
- Initial release for Cortensor Hackathon #5.
- Three read-only CoinGecko tools: `get_coin_price`, `get_top_movers`,
  `get_market_overview`, each returning a `retrieved_at` UTC timestamp.
- Durable sessions, so follow-ups like "And SOL?" work in one conversation.
- Model pinned to free `meta/muse-ember-1.1:free` on OpenRouter.
- Optional CoinGecko Pro/Analyst or Demo key support via environment.

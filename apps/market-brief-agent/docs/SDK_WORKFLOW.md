# SDK Workflow - Market Brief Agent

Built on the OpenMinion 0.1 Python SDK (`openminion==0.1.24`).

1. `market_brief/tools.py` declares three tools with
   `@tool(min_scope="READ_ONLY", idempotent=True)`, so the default action
   policy runs them without a confirmation prompt:
   - `get_coin_price` - USD price and 24h change for one coin; tickers
     (BTC, SOL, ETH) and CoinGecko ids both work.
   - `get_top_movers` - top gainers or losers over 24h within the top 100
     coins by market cap.
   - `get_market_overview` - total market cap, 24h change, BTC dominance,
     active coin count.
   Every tool result carries a `retrieved_at` UTC timestamp.
2. `market_brief/agent.py` builds an `Agent` with strict instructions:
   answer only from tool numbers, never from model memory, and cite the
   fetch time in every answer.
3. The model is pinned explicitly to the free
   `meta/muse-ember-1.1:free` on OpenRouter in `.openminion/agents.json`
   and in code, so the default provider preset can never silently point a
   run at a paid model.
4. Sessions are durable per session id, so follow-ups like "And SOL?"
   keep context in the same conversation.

Data comes from the public CoinGecko API with no key and no account. If
`COINGECKO_API_KEY` (Pro/Analyst) or `COINGECKO_DEMO_API_KEY` (free Demo)
is set in the environment, the same tools use it for higher rate limits;
keys are never stored in this repository.

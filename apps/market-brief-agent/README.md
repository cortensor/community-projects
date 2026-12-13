# Market Brief Agent

A small OpenMinion agent that answers crypto market questions with live
numbers instead of model memory. Ask it how BTC is doing and it fetches
the price from CoinGecko first, then quotes the exact figures back to
you, with the time they were pulled.

Built for Cortensor Hackathon #5 with the OpenMinion 0.1 SDK.

## What it does

Three read-only tools, all hitting the public CoinGecko API by default
(no key, no account). If you set `COINGECKO_API_KEY` (Pro/Analyst) or
`COINGECKO_DEMO_API_KEY` (free Demo) in the environment, the same tools
use your key for higher rate limits; keys are never stored in this repo:

- `get_coin_price` — USD price and 24h change for one coin. Tickers
  work (`BTC`, `SOL`, `ETH`) as well as CoinGecko ids.
- `get_top_movers` — top gainers or losers over 24h, ranked within
  the top 100 coins by market cap.
- `get_market_overview` — total market cap, 24h change, BTC
  dominance, active coin count.

The agent keeps one conversation per session id, so follow-ups like
"And SOL?" work without repeating yourself. Every answer cites the
numbers its tools returned and the UTC time they were fetched.

## Run it

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

# Set your OpenRouter key, then ask a question.
export OPENROUTER_API_KEY="<your-openrouter-key>"
.venv/bin/python -m market_brief.agent "How is BTC doing today?"

# Keep follow-ups in one session:
.venv/bin/python -m market_brief.agent --session demo-1 "And SOL?"
```

`run.py` is a convenience launcher for environments that hand out the
OpenRouter credential as a short-lived surrogate instead of a static
key. It fetches the surrogate at launch, sets `OPENROUTER_API_KEY`
for the agent process only, and never prints or stores it.

The model is pinned to `meta/muse-ember-1.1:free` in
`.openminion/agents.json` and in `market_brief/agent.py`, so the
default provider preset can never silently point the run at a paid
model. You can pass `--model` to try another free OpenRouter model.

## Example

```
$ python3 run.py "Who are the top 3 gainers today, and how is the
  overall crypto market doing?"

[tool] get_top_movers(limit=3, direction=gainers) -> [...]
[tool] get_market_overview() -> [...]

Top 3 Gainers (24h)
1. Bitcoin (BTC) — $46,483, up +7.57%
2. Ethereum (ETH) — $1,431.25, up +6.95%
3. Tether (USDT) — $0.999347, up +0.02%

Overall Market
The total crypto market cap sits at $1.728 trillion, up +2.84% over
the past 24 hours, with Bitcoin dominance at 53.82%.
```

Full transcripts from the test runs are in
`tests/transcript-2026-12-07.md`.

## How the SDK workflow fits together

1. `market_brief/tools.py` declares the three tools with
   `@tool(min_scope="READ_ONLY", idempotent=True)`, so the default
   action policy runs them without a confirmation prompt.
2. `market_brief/agent.py` builds an `Agent` with strict
   instructions (answer only from tool numbers, cite the fetch time),
   the three tools, a session id, and an explicit free model.
3. `Agent.run()` sends the question through the runtime, the model
   picks tools, the tools hit CoinGecko, and the model writes a short
   brief from the results.
4. `run.py` keeps the OpenRouter credential out of the repo: the
   config file carries an empty `api_key` and the key arrives through
   the `OPENROUTER_API_KEY` environment variable at launch.

## Files

- `market_brief/tools.py` — the three CoinGecko tools
- `market_brief/agent.py` — agent setup, instructions, CLI
- `run.py` — launcher (credential surrogate + proxy fix)
- `.openminion/agents.json` — runtime config, OpenRouter provider,
  free model pinned, no secrets inside
- `requirements.txt` — `openminion==0.1.24`
- `docs/BUILDING-BLOCKS-TESTED.md` — rough edges found while
  building, with reproduction steps
- `docs/WHAT-WE-LEARNED.md` — what we would tell the OpenMinion
  team
- `tests/` — raw logs and the test transcript

## Limits

- CoinGecko's free public API is rate limited, so back-to-back
  questions can occasionally return a missing 24h change. The price
  tool falls back to the markets endpoint in that case. Setting your
  own Demo or Pro/Analyst key (see above) raises the limit. On
  2026-12-12 the public-path numbers were cross-checked against
  CoinGecko Analyst (Pro API) data and agreed.
- The free OpenRouter tier allows 50 requests a day, which is plenty
  for building and demoing, but not for heavy use.
- Prices are a point-in-time read. The agent says when the numbers
  were fetched and never gives investment advice.

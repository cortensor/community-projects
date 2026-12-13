"""Read-only market-data tools for the Market Brief Agent.

By default every tool talks to the public CoinGecko API (no key, no
account) and returns a short JSON string the model quotes from. If the
operator sets COINGECKO_API_KEY (a Pro/Analyst key) or
COINGECKO_DEMO_API_KEY (a free Demo key) in the environment, the same
tools use that key for higher rate limits. Keys are read from the
environment at call time only and are never stored in this repo.
Tools print one line to stderr when they run, so a terminal demo shows
exactly which live data the answer is built on.
"""

from __future__ import annotations

import datetime
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request

from openminion import tool

BASE_URL = "https://api.coingecko.com/api/v3"
PRO_BASE_URL = "https://pro-api.coingecko.com/api/v3"
USER_AGENT = "market-brief-agent/0.1 (cortensor-hackathon-5)"
TIMEOUT_SECONDS = 20

# Common tickers -> CoinGecko ids, so the model can pass "BTC" or "sol".
SYMBOL_TO_ID = {
    "btc": "bitcoin",
    "eth": "ethereum",
    "sol": "solana",
    "usdt": "tether",
    "usdc": "usd-coin",
    "bnb": "binancecoin",
    "xrp": "ripple",
    "doge": "dogecoin",
    "ada": "cardano",
    "avax": "avalanche-2",
    "link": "chainlink",
    "dot": "polkadot",
    "trx": "tron",
    "ton": "the-open-network",
    "sui": "sui",
    "ltc": "litecoin",
    "near": "near",
    "atom": "cosmos",
    "arb": "arbitrum",
    "op": "optimism",
    "inj": "injective-protocol",
    "ftm": "fantom",
    "matic": "matic-network",
    "pepe": "pepe",
}


def _endpoint() -> tuple[str, dict[str, str]]:
    """Pick base URL and auth header from the environment.

    A Pro/Analyst key (COINGECKO_API_KEY) goes to pro-api.coingecko.com
    with x-cg-pro-api-key; a free Demo key (COINGECKO_DEMO_API_KEY)
    stays on api.coingecko.com with x-cg-demo-api-key. With neither
    set, requests are public and unauthenticated.
    """
    headers = {"User-Agent": USER_AGENT}
    pro_key = os.environ.get("COINGECKO_API_KEY", "").strip()
    if pro_key:
        headers["x-cg-pro-api-key"] = pro_key
        return PRO_BASE_URL, headers
    demo_key = os.environ.get("COINGECKO_DEMO_API_KEY", "").strip()
    if demo_key:
        headers["x-cg-demo-api-key"] = demo_key
    return BASE_URL, headers


def _fetch(path: str, params: dict[str, str]) -> dict:
    base_url, headers = _endpoint()
    url = base_url + path + "?" + urllib.parse.urlencode(params)
    request = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"CoinGecko HTTP {exc.code} on {path}") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError(f"CoinGecko unreachable: {exc.reason}") from exc


def _now_utc() -> str:
    """UTC timestamp for tool results.

    OpenMinion's finance grounding check refuses answers built on
    undated evidence, so every tool result carries its fetch time.
    """
    return (
        datetime.datetime.now(datetime.timezone.utc)
        .replace(microsecond=0)
        .isoformat()
        .replace("+00:00", "Z")
    )


def _log(call: str, result) -> None:
    print(f"[tool] {call} -> {json.dumps(result)}", file=sys.stderr)


def _resolve_coin(coin: str) -> str:
    cleaned = coin.strip().lower()
    return SYMBOL_TO_ID.get(cleaned, cleaned)


@tool(min_scope="READ_ONLY", idempotent=True)
def get_coin_price(coin: str) -> str:
    """Current USD price and 24h change for one coin.

    Pass a ticker (BTC, SOL, ETH) or a CoinGecko id (bitcoin, solana).
    Returns JSON like {"coin": "bitcoin", "usd": 46554, "usd_24h_change": 7.96}.
    """
    coin_id = _resolve_coin(coin)
    data = _fetch(
        "/simple/price",
        {"ids": coin_id, "vs_currencies": "usd", "include_24h_change": "true"},
    )
    entry = data.get(coin_id)
    if not entry:
        return {"coin": coin_id, "retrieved_at": _now_utc(), "error": "no data for this coin"}
    change = entry.get("usd_24h_change")
    if change is None:
        # /simple/price sometimes omits the change; fall back to the
        # markets endpoint, which always carries price_change_percentage_24h.
        markets = _fetch(
            "/coins/markets",
            {"vs_currency": "usd", "ids": coin_id, "price_change_percentage": "24h"},
        )
        if markets:
            change = markets[0].get("price_change_percentage_24h")
    result = {
        "coin": coin_id,
        "usd": entry.get("usd"),
        "usd_24h_change": round(change, 2) if change is not None else None,
        "retrieved_at": _now_utc(),
    }
    _log(f"get_coin_price({coin_id})", result)
    return result


@tool(min_scope="READ_ONLY", idempotent=True)
def get_top_movers(limit: int = 5, direction: str = "gainers") -> str:
    """Top 24h movers among the largest 100 coins by market cap.

    direction is "gainers" or "losers". Returns a JSON list of
    {"coin", "symbol", "usd", "usd_24h_change"} entries.
    """
    limit = max(1, min(int(limit), 10))
    order = (
        "percent_change_24h_desc"
        if direction.strip().lower().startswith("gain")
        else "percent_change_24h_asc"
    )
    data = _fetch(
        "/coins/markets",
        {
            "vs_currency": "usd",
            "order": order,
            "per_page": str(limit),
            "page": "1",
            "price_change_percentage": "24h",
        },
    )
    movers = [
        {
            "coin": item.get("id"),
            "symbol": (item.get("symbol") or "").upper(),
            "usd": item.get("current_price"),
            "usd_24h_change": (
                round(item["price_change_percentage_24h"], 2)
                if item.get("price_change_percentage_24h") is not None
                else None
            ),
            "retrieved_at": _now_utc(),
        }
        for item in data
    ]
    result = movers
    _log(f"get_top_movers(limit={limit}, direction={direction})", result)
    return result


@tool(min_scope="READ_ONLY", idempotent=True)
def get_market_overview() -> str:
    """Global crypto market snapshot: total cap, 24h change, BTC dominance."""
    data = _fetch("/global", {})
    payload = data.get("data", {})
    result = {
        "total_market_cap_usd": payload.get("total_market_cap", {}).get("usd"),
        "total_market_cap_change_24h": payload.get(
            "market_cap_change_percentage_24h_usd"
        ),
        "btc_dominance_pct": payload.get("market_cap_percentage", {}).get("btc"),
        "active_cryptocurrencies": payload.get("active_cryptocurrencies"),
        "retrieved_at": _now_utc(),
    }
    _log("get_market_overview()", result)
    return result

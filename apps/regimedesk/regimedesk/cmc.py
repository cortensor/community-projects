"""Keyless CoinMarketCap public-API client (Python standard library only).

Uses CoinMarketCap's keyless public API base
``https://pro-api.coinmarketcap.com/public-api`` — no API key, no credits,
no card. The anonymous rate limit is tight, so every call retries HTTP 429
with backoff (validation errors never retry).

Endpoints used:
  - GET /v1/global-metrics/quotes/latest
  - GET /v3/cryptocurrency/listings/latest
"""

from __future__ import annotations

import json
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any, Callable

BASE_URL = "https://pro-api.coinmarketcap.com/public-api"
USER_AGENT = "regimedesk/0.1 (OpenMinion hackathon agent)"

# CMC error codes that mean "rate limited" (plus HTTP 429).
_RATE_LIMIT_CODES = {1008, 1009, 1010, 1011}


class CMCError(RuntimeError):
    """A CoinMarketCap call failed in a way the caller should surface."""


@dataclass(frozen=True)
class GlobalMetrics:
    btc_dominance: float
    eth_dominance: float
    total_market_cap_usd: float
    market_cap_change_24h_pct: float
    stablecoin_market_cap_usd: float
    total_volume_24h_usd: float
    volume_change_24h_pct: float
    last_updated: str

    @property
    def stablecoin_share_pct(self) -> float:
        if self.total_market_cap_usd <= 0:
            return 0.0
        return 100.0 * self.stablecoin_market_cap_usd / self.total_market_cap_usd

    def to_dict(self) -> dict[str, Any]:
        return {
            "btc_dominance_pct": round(self.btc_dominance, 2),
            "eth_dominance_pct": round(self.eth_dominance, 2),
            "total_market_cap_usd": round(self.total_market_cap_usd, 2),
            "market_cap_change_24h_pct": round(self.market_cap_change_24h_pct, 3),
            "stablecoin_market_cap_usd": round(self.stablecoin_market_cap_usd, 2),
            "stablecoin_share_pct": round(self.stablecoin_share_pct, 2),
            "total_volume_24h_usd": round(self.total_volume_24h_usd, 2),
            "volume_change_24h_pct": round(self.volume_change_24h_pct, 3),
            "last_updated": self.last_updated,
        }


@dataclass(frozen=True)
class Listing:
    rank: int
    symbol: str
    name: str
    price_usd: float
    percent_change_24h: float
    percent_change_7d: float
    volume_24h_usd: float
    market_cap_usd: float


def _error_code(status: dict[str, Any]) -> int | None:
    """Normalize CMC's error_code (int on some endpoints, str on others)."""
    code = status.get("error_code")
    if code is None:
        return None
    try:
        return int(code)
    except (TypeError, ValueError):
        return -1


def _is_rate_limited(status: dict[str, Any], http_code: int | None) -> bool:
    if http_code == 429:
        return True
    code = _error_code(status)
    if code is not None and code in _RATE_LIMIT_CODES:
        return True
    message = str(status.get("error_message") or "").lower()
    return "rate limit" in message or "too many requests" in message


def fetch_json(
    path: str,
    *,
    opener: Callable[..., Any] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    max_attempts: int = 4,
) -> dict[str, Any]:
    """GET ``BASE_URL + path`` and return the decoded JSON payload.

    Retries rate limits with 15s/30s/60s backoff. ``opener`` is injectable
    for tests (defaults to ``urllib.request.urlopen``).
    """
    url = BASE_URL + path
    open_fn = opener or urllib.request.urlopen
    backoffs = [15.0, 30.0, 60.0]
    last_error: Exception | None = None
    for attempt in range(max_attempts):
        request = urllib.request.Request(
            url, headers={"Accept": "application/json", "User-Agent": USER_AGENT}
        )
        try:
            with open_fn(request, timeout=30) as response:
                payload = json.loads(response.read())
        except urllib.error.HTTPError as exc:
            if exc.code == 429 and attempt < max_attempts - 1:
                sleep(backoffs[min(attempt, len(backoffs) - 1)])
                last_error = exc
                continue
            raise CMCError(f"CMC HTTP {exc.code} for {path}: {exc.reason}") from exc
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            raise CMCError(f"CMC request failed for {path}: {exc}") from exc

        status = payload.get("status") or {}
        if _is_rate_limited(status, None) and attempt < max_attempts - 1:
            sleep(backoffs[min(attempt, len(backoffs) - 1)])
            last_error = CMCError(f"CMC rate limited on {path}")
            continue
        error_code = _error_code(status)
        if error_code not in (0, None):
            raise CMCError(
                f"CMC error {error_code} for {path}: {status.get('error_message')}"
            )
        return payload
    raise CMCError(f"CMC rate limit persisted after {max_attempts} attempts: {last_error}")


def parse_global_metrics(payload: dict[str, Any]) -> GlobalMetrics:
    data = payload.get("data") or {}
    quote = (data.get("quote") or {}).get("USD") or {}
    try:
        return GlobalMetrics(
            btc_dominance=float(data["btc_dominance"]),
            eth_dominance=float(data.get("eth_dominance") or 0.0),
            total_market_cap_usd=float(quote["total_market_cap"]),
            market_cap_change_24h_pct=float(
                quote.get("total_market_cap_yesterday_percentage_change") or 0.0
            ),
            stablecoin_market_cap_usd=float(quote.get("stablecoin_market_cap") or 0.0),
            total_volume_24h_usd=float(quote.get("total_volume_24h") or 0.0),
            volume_change_24h_pct=float(
                quote.get("total_volume_24h_yesterday_percentage_change") or 0.0
            ),
            last_updated=str(data.get("last_updated") or quote.get("last_updated") or ""),
        )
    except (KeyError, TypeError, ValueError) as exc:
        raise CMCError(f"Unexpected global-metrics payload shape: {exc}") from exc


def _usd_quote(raw_quote: Any) -> dict[str, Any]:
    """v3 listings return ``quote`` as a list; v1-style payloads use a dict."""
    if isinstance(raw_quote, list):
        for entry in raw_quote:
            if isinstance(entry, dict) and entry.get("symbol") == "USD":
                return entry
        return raw_quote[0] if raw_quote and isinstance(raw_quote[0], dict) else {}
    if isinstance(raw_quote, dict):
        usd = raw_quote.get("USD")
        return usd if isinstance(usd, dict) else raw_quote
    return {}


def parse_listings(payload: dict[str, Any]) -> list[Listing]:
    rows = payload.get("data") or []
    listings: list[Listing] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        quote = _usd_quote(row.get("quote"))
        try:
            listings.append(
                Listing(
                    rank=int(row.get("cmc_rank") or 0),
                    symbol=str(row.get("symbol") or "?"),
                    name=str(row.get("name") or ""),
                    price_usd=float(quote.get("price") or 0.0),
                    percent_change_24h=float(quote.get("percent_change_24h") or 0.0),
                    percent_change_7d=float(quote.get("percent_change_7d") or 0.0),
                    volume_24h_usd=float(quote.get("volume_24h") or 0.0),
                    market_cap_usd=float(quote.get("market_cap") or 0.0),
                )
            )
        except (TypeError, ValueError):
            continue
    return listings


def fetch_global_metrics(**kwargs: Any) -> GlobalMetrics:
    return parse_global_metrics(fetch_json("/v1/global-metrics/quotes/latest", **kwargs))


def fetch_listings(limit: int = 100, **kwargs: Any) -> list[Listing]:
    if limit < 1:
        raise CMCError("listings limit must be >= 1")
    payload = fetch_json(
        f"/v3/cryptocurrency/listings/latest?start=1&limit={limit}&convert=USD",
        **kwargs,
    )
    return parse_listings(payload)

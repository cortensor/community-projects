"""Read-only data sources: CoinGecko onchain (GeckoTerminal) and a public Solana RPC.

No API keys. No wallet connection. Only public, read-only calls. Responses are cached for a
minute because the keyless CoinGecko endpoint has a small per-IP limit.
"""

from __future__ import annotations

import json
import os
import re
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import Any, Optional

from .flags import TokenReport

GECKO = os.environ.get("MINTWISE_GECKO_BASE", "https://api.geckoterminal.com/api/v2")
RPC_URLS = [u for u in os.environ.get("MINTWISE_RPC_URLS", "https://api.mainnet-beta.solana.com,https://solana-rpc.publicnode.com").split(",") if u]
ATTRIBUTION = "Data provided by CoinGecko (https://www.coingecko.com/en/api)"
WSOL = "So11111111111111111111111111111111111111112"
TOKEN_PROGRAMS = ["TokenkegQfeZyiNwAJbNbGKPFXCWuBvf9Ss623VQ5DA", "TokenzQdBNbLqP5VEhdkAS6EPFLC1PHnBqCXEpPxuEb"]
_B58 = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")

_cache: dict[str, tuple[float, str]] = {}


class SourceError(RuntimeError):
    pass


def is_address(s: str) -> bool:
    return bool(_B58.match(s or ""))


def _request(url: str, body: Optional[bytes] = None, ttl: float = 60.0) -> str:
    key = url + (body.decode() if body else "")
    hit = _cache.get(key)
    if hit and time.time() - hit[0] < ttl:
        return hit[1]
    last: Optional[Exception] = None
    for attempt in range(3):
        req = urllib.request.Request(url, data=body, headers={"Accept": "application/json", "User-Agent": "mintwise/0.1", **({"Content-Type": "application/json"} if body else {})})
        try:
            with urllib.request.urlopen(req, timeout=25) as resp:
                text = resp.read().decode()
            _cache[key] = (time.time(), text)
            return text
        except urllib.error.HTTPError as e:
            last = e
            if e.code == 429 and attempt < 2:
                time.sleep(8 * (attempt + 1))
                continue
            if e.code == 404:
                raise SourceError("no market data for that address (HTTP 404)") from e
            raise SourceError(f"request to {urllib.parse.urlparse(url).netloc} failed (HTTP {e.code})") from e
        except Exception as e:  # network error
            last = e
            time.sleep(2)
    raise SourceError(f"request failed: {last}")


def _f(v: Any) -> Optional[float]:
    try:
        return None if v is None else float(v)
    except (TypeError, ValueError):
        return None


MIN_UNIQUE_TRADERS = 20


def _vol(pool: dict) -> float:
    return _f((pool.get("volume_usd") or {}).get("h24")) or 0.0


def _ordered_top_pools(root: dict) -> list[dict]:
    """Top pools in the order of relationships.top_pools (included can come back in another order)."""
    included = [p for p in root.get("included", []) if "attributes" in p]
    by_id = {p.get("id"): p for p in included}
    order = [x.get("id") for x in (((root.get("data") or {}).get("relationships") or {}).get("top_pools") or {}).get("data", [])]
    ordered = [by_id[i] for i in order if i in by_id]
    seen = {p.get("id") for p in ordered}
    ordered += [p for p in included if p.get("id") not in seen]
    return [p["attributes"] for p in ordered]


def parse_report(address: str, info_json: str, token_json: str, pools_json: Optional[str] = None) -> TokenReport:
    info = json.loads(info_json)["data"]["attributes"]
    root = json.loads(token_json)
    token = root["data"]["attributes"]
    pools = _ordered_top_pools(root)
    # The pools list sorted by 24h volume is a better view than the 3 "top" pools, which can be
    # brand-new pools with very few traders. Use it when it is available.
    ranked: list[dict] = []
    if pools_json:
        try:
            ranked = [p["attributes"] for p in json.loads(pools_json).get("data", []) if "attributes" in p]
        except (ValueError, AttributeError, TypeError):
            ranked = []
    age_pools = ranked or pools
    trade_pool = max(ranked or pools, key=_vol) if (ranked or pools) else {}
    created = [p["pool_created_at"] for p in age_pools if p.get("pool_created_at")]
    holders = info.get("holders")
    holders = holders if isinstance(holders, dict) else {}
    tx = ((trade_pool.get("transactions") or {}).get("h24")) or {}
    traders = tx.get("unique_traders")
    thin = isinstance(traders, (int, float)) and traders < MIN_UNIQUE_TRADERS
    liq = _f(token.get("total_reserve_in_usd"))
    if liq is None:
        reserves = [_f(p.get("reserve_in_usd")) for p in pools]
        reserves = [x for x in reserves if x is not None]
        liq = sum(reserves) if reserves else None
    dist = holders.get("distribution_percentage")
    return TokenReport(
        address=address,
        name=token.get("name") or info.get("name") or "Unknown token",
        symbol=token.get("symbol") or info.get("symbol") or "?",
        price_usd=_f(token.get("price_usd")),
        change_24h_pct=_f(((trade_pool.get("price_change_percentage")) or {}).get("h24")),
        liquidity_usd=liq,
        fdv_usd=_f(token.get("fdv_usd")),
        volume_24h_usd=_f(((token.get("volume_usd")) or {}).get("h24")),
        holders=holders.get("count"),
        top10_pct=_f(dist.get("top_10")) if isinstance(dist, dict) else None,
        mint_authority=info.get("mint_authority"),
        freeze_authority=info.get("freeze_authority"),
        honeypot=info.get("is_honeypot"),
        gt_score=_f(info.get("gt_score")),
        oldest_pool_created_at=min(created) if created else None,
        buys_24h=None if thin else tx.get("buys"),
        sells_24h=None if thin else tx.get("sells"),
    )


def token_report(address: str) -> TokenReport:
    if not is_address(address):
        raise SourceError("that is not a Solana token address")
    info = _request(f"{GECKO}/networks/solana/tokens/{address}/info")
    token = _request(f"{GECKO}/networks/solana/tokens/{address}?include=top_pools")
    try:
        pools = _request(f"{GECKO}/networks/solana/tokens/{address}/pools?sort=h24_volume_usd_desc")
    except SourceError:
        pools = None  # fall back to the top pools in the token response
    return parse_report(address, info, token, pools)


def quotes(mints: list[str]) -> dict[str, dict]:
    """Symbol, price and liquidity for up to 30 mints per call."""
    out: dict[str, dict] = {}
    uniq = list(dict.fromkeys(mints))
    for i in range(0, len(uniq), 30):
        chunk = uniq[i : i + 30]
        body = _request(f"{GECKO}/networks/solana/tokens/multi/" + ",".join(chunk), ttl=30)
        for item in json.loads(body).get("data", []):
            a = item["attributes"]
            out[a["address"]] = {"symbol": a.get("symbol"), "price": _f(a.get("price_usd")), "liquidity": _f(a.get("total_reserve_in_usd"))}
    return out


def _rpc(method: str, params: list) -> Any:
    payload = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params}).encode()
    last: Optional[Exception] = None
    for url in RPC_URLS:
        try:
            res = json.loads(_request(url, payload, ttl=30))
            if "error" in res:
                raise SourceError(str(res["error"].get("message", "rpc error")))
            return res["result"]
        except Exception as e:
            last = e
    raise SourceError(f"Solana RPC unavailable: {last}")


def parse_token_accounts(result: dict) -> dict[str, float]:
    out: dict[str, float] = {}
    for item in result.get("value", []):
        info = item["account"]["data"]["parsed"]["info"]
        amt = _f(info["tokenAmount"].get("uiAmountString")) or 0.0
        if amt > 0:
            out[info["mint"]] = out.get(info["mint"], 0.0) + amt
    return out


def wallet_tokens(owner: str) -> dict[str, float]:
    """Mint -> balance for every token the public wallet address holds (read-only)."""
    if not is_address(owner):
        raise SourceError("that is not a Solana wallet address")
    out: dict[str, float] = {}
    for program in TOKEN_PROGRAMS:
        res = _rpc("getTokenAccountsByOwner", [owner, {"programId": program}, {"encoding": "jsonParsed"}])
        for mint, amt in parse_token_accounts(res).items():
            out[mint] = out.get(mint, 0.0) + amt
    return out

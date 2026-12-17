from __future__ import annotations

import difflib
import re
from typing import Any

from solguard.cg_client import CoinGeckoClient


WSOL_MINT = "So11111111111111111111111111111111111111112"
MINT_FULL_RE = re.compile(r"^[1-9A-HJ-NP-Za-km-z]{32,44}$")

# Verified high-liquidity Solana blue-chips (0 API calls & protects against spoofed ticker clones)
BLUECHIP_SOLANA: dict[str, dict[str, Any]] = {
    "SOL": {"mint": WSOL_MINT, "symbol": "SOL", "name": "Solana (Native SOL + WSOL)", "is_native_sol": True},
    "SOLANA": {"mint": WSOL_MINT, "symbol": "SOL", "name": "Solana (Native SOL + WSOL)", "is_native_sol": True},
    "WSOL": {"mint": WSOL_MINT, "symbol": "SOL", "name": "Solana (Native SOL + WSOL)", "is_native_sol": True},
    "JUP": {"mint": "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN", "symbol": "JUP", "name": "Jupiter"},
    "JUPITER": {"mint": "JUPyiwrYJFskUPiHa7hkeR8VUtAeFoSYbKedZNsDvCN", "symbol": "JUP", "name": "Jupiter"},
    "BONK": {"mint": "DezXAZ8z7PnrnRJjz3wXBoRgixCa6xjnB7YaB1pPB263", "symbol": "BONK", "name": "Bonk"},
    "WIF": {"mint": "EKpQGSJtjMFqKZ9KQanSqYXRcF8fBopzLHYxdM65zcjm", "symbol": "WIF", "name": "dogwifhat"},
    "RAY": {"mint": "4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R", "symbol": "RAY", "name": "Raydium"},
    "RAYDIUM": {"mint": "4k3Dyjzvzp8eMZWUXbBCjEvwSkkk59S5iCNLY3QrkX6R", "symbol": "RAY", "name": "Raydium"},
    "JTO": {"mint": "jtojtomepa8beP8AuQc6eXt5FriJwfFMwQx2v2f9mCL", "symbol": "JTO", "name": "Jito"},
    "JITO": {"mint": "jtojtomepa8beP8AuQc6eXt5FriJwfFMwQx2v2f9mCL", "symbol": "JTO", "name": "Jito"},
    "PYTH": {"mint": "HZ1JovNiVvGrGNiiYvEozEVgZ58xaU3RKwX8eACQBCt3", "symbol": "PYTH", "name": "Pyth Network"},
    "ORCA": {"mint": "orcaEKTdK7LKz57vaAYr9QeNsVEPfiu6QeMU1kektZE", "symbol": "ORCA", "name": "Orca"},
    "POPCAT": {"mint": "7GCihgDB8fe6KNjn2MYtkzZcRjQy3t9GHdC8uHYmW2hr", "symbol": "POPCAT", "name": "Popcat"},
    "PENGU": {"mint": "2zMMhcVQEXDtdEjfvsFS7S7D5oUodfJHE8vd1gnBouau", "symbol": "PENGU", "name": "Pudgy Penguins"},
    "FARTCOIN": {"mint": "9BB6NFEcjBCtnNLFko2FqVQBq8HHM13kCyYcdQbgpump", "symbol": "FARTCOIN", "name": "Fartcoin"},
    "TRUMP": {"mint": "6p6xgHyF7AeE6TZkSmFsko444wqoP15icUSqi2jfGiPN", "symbol": "TRUMP", "name": "Official Trump"},
    "MSOL": {"mint": "mSoLzYCxHdYgdzU16g5QSh3i5K3z3KZK7ytfqcJm7So", "symbol": "mSOL", "name": "Marinade Staked SOL"},
    "JITOSOL": {"mint": "J1toso1uCk3RLmjorhTtrVwY9HJ7X8V9yYac6Y7kGCPn", "symbol": "JitoSOL", "name": "Jito Staked SOL"},
    "RENDER": {"mint": "rndrizKT3MK1iimdxRdWabcF7Zg7AR5T4nud4EkHBof", "symbol": "RENDER", "name": "Render"},
    "HNT": {"mint": "hntyVP6YFm1Hg25TN9WGLqM12b8TQmcknKrdu1oxWux", "symbol": "HNT", "name": "Helium"},
    "USDC": {"mint": "EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v", "symbol": "USDC", "name": "USD Coin"},
    "USDT": {"mint": "Es9vMFrzaCERmJfrF4H2FYD4KCoNkY11McCe8BenwNYB", "symbol": "USDT", "name": "Tether"},
}


def _strip_net(raw_id: str | None) -> str | None:
    if not raw_id:
        return None
    return raw_id[len("solana_") :] if raw_id.startswith("solana_") else raw_id


def _search_solana_pools(client: CoinGeckoClient, query: str) -> list[dict[str, Any]]:
    res = client.get(
        "/onchain/search/pools",
        params={"query": query, "network": "solana", "include": "base_token,quote_token"},
        ttl_seconds=300,
    )
    if not res["ok"]:
        return []

    payload = res["data"] or {}
    pools = payload.get("data") or []
    included = payload.get("included") or []
    token_map: dict[str, dict[str, Any]] = {}
    for inc in included:
        if inc.get("type") == "token":
            token_map[inc["id"]] = inc.get("attributes") or {}

    by_mint: dict[str, dict[str, Any]] = {}
    for p in pools:
        attrs = p.get("attributes") or {}
        rels = p.get("relationships") or {}
        liq = float(attrs.get("reserve_in_usd") or 0.0)
        vol = float((attrs.get("volume_usd") or {}).get("h24") or 0.0)
        for side in ("base_token", "quote_token"):
            tid = ((rels.get(side) or {}).get("data") or {}).get("id")
            mint = _strip_net(tid)
            if not mint:
                continue
            tmeta = token_map.get(tid or "", {})
            sym = str(tmeta.get("symbol") or "").strip()
            name = str(tmeta.get("name") or "").strip()
            if not sym:
                continue
            prev = by_mint.get(mint)
            if not prev or liq > prev["liquidity_usd"]:
                by_mint[mint] = {
                    "mint": mint,
                    "symbol": sym,
                    "name": name or sym,
                    "liquidity_usd": round(liq, 2),
                    "volume_24h_usd": round(vol, 2),
                }

    return sorted(by_mint.values(), key=lambda x: (x["liquidity_usd"], x["volume_24h_usd"]), reverse=True)


def resolve_token_input(raw_query: str, client: CoinGeckoClient) -> dict[str, Any]:
    q = raw_query.strip().lstrip("$")
    if not q:
        return {"ok": False, "query": raw_query, "error": "Empty token query.", "suggestions": []}

    # 1. Direct Solana Mint address
    if MINT_FULL_RE.fullmatch(q):
        return {
            "ok": True,
            "mint": q,
            "symbol": "SOL" if q == WSOL_MINT else None,
            "is_native_sol": q == WSOL_MINT,
            "resolved_via": "mint_address",
        }

    q_up = q.upper()

    # 2. Instant verified blue-chip lookup (0 API calls)
    if q_up in BLUECHIP_SOLANA:
        hit = BLUECHIP_SOLANA[q_up]
        return {
            "ok": True,
            "mint": hit["mint"],
            "symbol": hit["symbol"],
            "name": hit["name"],
            "is_native_sol": bool(hit.get("is_native_sol", False)),
            "resolved_via": "verified_solana_registry",
        }

    # 3. Live CoinGecko Solana onchain pool search
    matches = _search_solana_pools(client, q)
    exact = [m for m in matches if m["symbol"].upper() == q_up or m["name"].upper() == q_up]
    if exact:
        best = exact[0]
        return {
            "ok": True,
            "mint": best["mint"],
            "symbol": best["symbol"],
            "name": best["name"],
            "is_native_sol": best["mint"] == WSOL_MINT,
            "resolved_via": "coingecko_onchain_search",
        }

    # 4. Typo / Fuzzy suggestions ("Did you mean...?")
    suggestions: list[dict[str, Any]] = []
    seen_mints: set[str] = set()

    def add_sug(item: dict[str, Any]) -> None:
        m = item["mint"]
        if m in seen_mints:
            return
        seen_mints.add(m)
        suggestions.append(item)

    # 4a. Fuzzy & prefix matches against verified Solana blue-chips
    keys = list(BLUECHIP_SOLANA.keys())
    close_keys = difflib.get_close_matches(q_up, keys, n=5, cutoff=0.5)
    for k in keys:
        if len(q_up) >= 3 and (k.startswith(q_up[:3]) or q_up.startswith(k)):
            if k not in close_keys:
                close_keys.append(k)
    for k in close_keys:
        b = BLUECHIP_SOLANA[k]
        add_sug({"symbol": b["symbol"], "name": b["name"], "mint": b["mint"], "liquidity_usd": None, "source": "verified"})

    # 4b. Partial matches from the initial CoinGecko search
    for m in matches[:5]:
        add_sug({**m, "source": "coingecko"})

    # 4c. Prefix fallback query on CoinGecko if still few results (e.g. "JUPIT" -> "JUP")
    if len(suggestions) < 3 and len(q) >= 3:
        for m in _search_solana_pools(client, q[:3])[:5]:
            add_sug({**m, "source": "coingecko_prefix"})

    return {
        "ok": False,
        "query": raw_query,
        "error": f"No exact Solana token found for '{raw_query}'.",
        "suggestions": suggestions[:5],
    }


def format_suggestions_text(res: dict[str, Any], html_mode: bool = False) -> str:
    sugs = res.get("suggestions") or []
    q = res.get("query", "")
    if not sugs:
        return f"Could not find Solana token '{q}'. Try pasting its Solana mint address."

    if html_mode:
        import html as _html
        lines = [f"❓ Could not find an exact Solana token for <code>{_html.escape(q)}</code>.", "", "<b>Did you mean one of these?</b>"]
        for s in sugs:
            liq = f" | Liq <code>${s['liquidity_usd']:,.0f}</code>" if s.get("liquidity_usd") else ""
            lines.append(
                f"• <b>{_html.escape(s['symbol'])}</b> ({_html.escape(s['name'])}){liq}\n"
                f"  Run: <code>/audit {_html.escape(s['symbol'])}</code> or <code>{_html.escape(s['mint'][:8])}...</code>"
            )
        return "\n".join(lines)

    lines = [f"[Dana] No exact Solana token matched '{q}'. Did you mean:"]
    for idx, s in enumerate(sugs, start=1):
        liq = f" | Liq: ${s['liquidity_usd']:,.0f}" if s.get("liquidity_usd") else ""
        lines.append(f"  {idx}. {s['symbol']} ({s['name']}) — {s['mint']}{liq}")
    lines.append(f"\nTip: run `python main.py report {sugs[0]['symbol']} --open`")
    return "\n".join(lines)

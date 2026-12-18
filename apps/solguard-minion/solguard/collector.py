from __future__ import annotations

from datetime import datetime, timezone
from statistics import median
from typing import Any

from solguard.cg_client import CoinGeckoClient
from solguard.resolver import WSOL_MINT
from solguard.solana_arm import fetch_jupiter_swap_quote, fetch_solana_mint_security


def _to_float(val: Any) -> float | None:
    if val is None or val == "":
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def _fmt_usd(val: float) -> str:
    abs_v = abs(val)
    if abs_v >= 1_000_000_000:
        return f"${val / 1_000_000_000:.2f}B"
    if abs_v >= 1_000_000:
        return f"${val / 1_000_000:.2f}M"
    if abs_v >= 1_000:
        return f"${val / 1_000:.2f}K"
    if abs_v >= 1:
        return f"${val:.4f}"
    return f"${val:.6f}"


def _fmt_supply(val: float, sym: str) -> str:
    if val >= 1_000_000_000:
        return f"{val / 1_000_000_000:.2f}B {sym}"
    if val >= 1_000_000:
        return f"{val / 1_000_000:.2f}M {sym}"
    return f"{val:,.0f} {sym}"


def _extract_list(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        return payload
    if isinstance(payload, dict) and isinstance(payload.get("data"), list):
        return payload["data"]
    return []


class DanaCollector:
    NETWORK = "solana"

    def __init__(self, client: CoinGeckoClient) -> None:
        self.client = client

    def collect(self, token_address: str, quote_usdc: float = 1000.0) -> dict[str, Any]:
        as_of = datetime.now(timezone.utc).replace(microsecond=0).isoformat()
        is_native_sol = token_address == WSOL_MINT
        facts: list[dict[str, Any]] = []
        unknowns: list[str] = []
        arms_status: dict[str, str] = {}
        metrics: dict[str, Any] = {}
        context_items: dict[str, list[dict[str, Any]]] = {"insights": [], "news": []}
        top_pools_summary: list[dict[str, Any]] = []
        ohlcv_series: list[dict[str, Any]] = []
        solana_execution: dict[str, Any] = {"swap_url": f"https://jup.ag/swap?sell=EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v&buy={token_address}"}
        native_sol_note: str | None = None

        def add_fact(
            arm: str,
            label: str,
            raw_value: float | int | str,
            display: str,
            source: str,
            computed: bool = False,
            formula: str | None = None,
            fetched_at: str | None = None,
        ) -> str:
            fid = f"F{len(facts) + 1:02d}"
            entry: dict[str, Any] = {
                "id": fid,
                "arm": arm,
                "label": label,
                "raw_value": raw_value,
                "display": display,
                "computed": computed,
                "source": source,
                "fetched_at": fetched_at or as_of,
            }
            if formula:
                entry["formula"] = formula
            facts.append(entry)
            return fid

        token_name = "Solana (SOL / WSOL)" if is_native_sol else "Unknown"
        token_symbol = "SOL" if is_native_sol else "UNKNOWN"
        coin_id: str | None = "solana" if is_native_sol else None
        f_price_id: str | None = None

        # --- Dual-Mode Native SOL Layer (when auditing SOL / WSOL) ---
        if is_native_sol:
            native_sol_note = (
                "Dual-asset coverage: Native SOL is Solana's L1 gas & staking asset, while WSOL "
                f"({WSOL_MINT}) is its 1:1 SPL token wrapper used in Solana DEX pools. "
                "Global market cap, circulating supply, and CEX+DEX volume come from Native SOL (/coins/solana); "
                "DEX liquidity pools, 30-day DEX OHLCV, SPL RPC checks, and Jupiter routing come from WSOL."
            )
            ep_native = "/coins/solana"
            res_native = self.client.get(
                ep_native,
                params={
                    "localization": "false",
                    "tickers": "false",
                    "market_data": "true",
                    "community_data": "false",
                    "developer_data": "false",
                    "sparkline": "false",
                },
                ttl_seconds=300,
            )
            if res_native["ok"]:
                arms_status["native_sol"] = "ok"
                md = (res_native["data"] or {}).get("market_data") or {}
                n_price = _to_float((md.get("current_price") or {}).get("usd"))
                n_mcap = _to_float((md.get("market_cap") or {}).get("usd"))
                n_fdv = _to_float((md.get("fully_diluted_valuation") or {}).get("usd"))
                n_vol = _to_float((md.get("total_volume") or {}).get("usd"))
                n_circ = _to_float(md.get("circulating_supply"))
                n_ath_chg = _to_float((md.get("ath_change_percentage") or {}).get("usd"))

                if n_price is not None:
                    metrics["price_usd"] = n_price
                    f_price_id = add_fact("native_sol", "Native SOL global spot price (USD)", n_price, _fmt_usd(n_price), f"GET {ep_native}", fetched_at=res_native["fetched_at"])
                if n_mcap is not None:
                    metrics["market_cap_usd"] = n_mcap
                    add_fact("native_sol", "Native SOL global market cap (USD)", n_mcap, _fmt_usd(n_mcap), f"GET {ep_native}", fetched_at=res_native["fetched_at"])
                if n_fdv is not None:
                    metrics["fdv_usd"] = n_fdv
                    add_fact("native_sol", "Native SOL FDV (USD)", n_fdv, _fmt_usd(n_fdv), f"GET {ep_native}", fetched_at=res_native["fetched_at"])
                if n_vol is not None:
                    add_fact("native_sol", "Native SOL 24h global volume (CEX+DEX)", n_vol, _fmt_usd(n_vol), f"GET {ep_native}", fetched_at=res_native["fetched_at"])
                if n_circ is not None:
                    add_fact("native_sol", "Native SOL circulating supply", round(n_circ, 2), _fmt_supply(n_circ, "SOL"), f"GET {ep_native}", fetched_at=res_native["fetched_at"])
                if n_ath_chg is not None:
                    add_fact("native_sol", "Native SOL drawdown from all-time high", round(n_ath_chg, 2), f"{n_ath_chg:.2f}%", f"GET {ep_native}", fetched_at=res_native["fetched_at"])
            else:
                arms_status["native_sol"] = f"error: {res_native['error']}"
                unknowns.append(f"Native SOL (/coins/solana) endpoint failed ({res_native['error']}); showing WSOL onchain data only.")

        # --- Arm 1: Onchain Market & Token Snapshot (WSOL if Native SOL) ---
        ep_token = f"/onchain/networks/{self.NETWORK}/tokens/{token_address}"
        res_token = self.client.get(ep_token, params={"include": "top_pools"}, ttl_seconds=300)

        if res_token["ok"]:
            arms_status["market"] = "ok"
            attrs = (res_token["data"].get("data") or {}).get("attributes") or {}
            if not is_native_sol:
                token_name = attrs.get("name") or token_name
                token_symbol = attrs.get("symbol") or token_symbol
                coin_id = attrs.get("coingecko_coin_id")

            prefix = "WSOL onchain " if is_native_sol else ""
            price = _to_float(attrs.get("price_usd"))
            fdv = _to_float(attrs.get("fdv_usd"))
            mcap = _to_float(attrs.get("market_cap_usd"))
            vol_24h = _to_float((attrs.get("volume_usd") or {}).get("h24"))
            total_reserve = _to_float(attrs.get("total_reserve_in_usd"))

            if price is not None:
                metrics.setdefault("price_usd", price)
                fid = add_fact("market", f"{prefix}Spot price (USD)", price, _fmt_usd(price), f"GET {ep_token}", fetched_at=res_token["fetched_at"])
                if not f_price_id:
                    f_price_id = fid
            if not is_native_sol:
                if fdv is not None:
                    metrics["fdv_usd"] = fdv
                    add_fact("market", "Fully diluted valuation (FDV)", fdv, _fmt_usd(fdv), f"GET {ep_token}", fetched_at=res_token["fetched_at"])
                if mcap is not None:
                    metrics["market_cap_usd"] = mcap
                    add_fact("market", "Verified market cap (USD)", mcap, _fmt_usd(mcap), f"GET {ep_token}", fetched_at=res_token["fetched_at"])
                else:
                    metrics["market_cap_verified"] = False
                    unknowns.append("CoinGecko verified market cap is null/unverified; FDV is shown separately and not substituted.")
            if vol_24h is not None:
                metrics["volume_24h_usd"] = vol_24h
                add_fact("market", f"{prefix}24h DEX volume (USD)", vol_24h, _fmt_usd(vol_24h), f"GET {ep_token}", fetched_at=res_token["fetched_at"])
            if total_reserve is not None:
                add_fact("market", f"{prefix}Single-sided token reserve across pools", total_reserve, _fmt_usd(total_reserve), f"GET {ep_token}", fetched_at=res_token["fetched_at"])
            if attrs.get("launchpad_details"):
                grad = attrs["launchpad_details"].get("completed")
                unknowns.append(f"Token includes bonding-curve launchpad metadata (graduated={grad}).")
        else:
            arms_status["market"] = f"error: {res_token['error']}"
            unknowns.append(f"Market arm failed ({res_token['error']}).")

        # --- Arm 2: Metadata & GT Security Score ---
        ep_info = f"/onchain/networks/{self.NETWORK}/tokens/{token_address}/info"
        res_info = self.client.get(ep_info, ttl_seconds=3600)

        if res_info["ok"]:
            arms_status["metadata"] = "ok"
            attrs = (res_info["data"].get("data") or {}).get("attributes") or {}
            if not is_native_sol:
                coin_id = coin_id or attrs.get("coingecko_coin_id")
            gt_score = _to_float(attrs.get("gt_score"))
            gt_verified = attrs.get("gt_verified")
            holders_obj = attrs.get("holders") or {}
            holder_count = holders_obj.get("count")
            dist_top10 = _to_float((holders_obj.get("distribution_percentage") or {}).get("top_10"))

            if gt_score is not None:
                metrics["gt_score"] = gt_score
                add_fact("metadata", "GeckoTerminal (GT) score", round(gt_score, 1), f"{gt_score:.1f}/100", f"GET {ep_info}", fetched_at=res_info["fetched_at"])
            if gt_verified is not None:
                metrics["gt_verified"] = bool(gt_verified)
                add_fact("metadata", "GT verified metadata", str(bool(gt_verified)), "Yes" if gt_verified else "No", f"GET {ep_info}", fetched_at=res_info["fetched_at"])
            if holder_count is not None:
                metrics["holder_count"] = int(holder_count)
                h_lbl = "WSOL wrapped token accounts (excludes native SOL wallets)" if is_native_sol else "Total onchain holders"
                add_fact("metadata", h_lbl, int(holder_count), f"{int(holder_count):,}", f"GET {ep_info}", fetched_at=res_info["fetched_at"])
            if dist_top10 is not None:
                metrics["info_top10_pct"] = dist_top10
                add_fact("metadata", "Top 10 holders share (all wallet types)", dist_top10, f"{dist_top10:.2f}%", f"GET {ep_info}", fetched_at=res_info["fetched_at"])
        else:
            arms_status["metadata"] = f"error: {res_info['error']}"
            unknowns.append(f"Metadata/GT score arm failed ({res_info['error']}).")

        # --- Arm 3: Liquidity & Top Pools ---
        ep_pools = f"/onchain/networks/{self.NETWORK}/tokens/{token_address}/pools"
        pool_params: dict[str, Any] = {"include": "base_token,quote_token,dex"}
        if is_native_sol:
            pool_params["sort"] = "h24_volume_usd_desc"
        res_pools = self.client.get(
            ep_pools,
            params=pool_params,
            ttl_seconds=300,
        )

        if res_pools["ok"]:
            raw_pools = res_pools["data"].get("data") or []
            # Filter out spoofed CLMM pools with inflated reserves (> $100M TVL but < 1% daily turnover)
            pools = []
            spoofed_filtered = 0
            for p in raw_pools:
                pa = p.get("attributes") or {}
                r_usd = _to_float(pa.get("reserve_in_usd")) or 0.0
                v_usd = _to_float((pa.get("volume_usd") or {}).get("h24")) or 0.0
                if (r_usd > 100_000_000 and v_usd < (r_usd * 0.01)) or (r_usd < 1_000 and v_usd > 100_000):
                    spoofed_filtered += 1
                    continue
                pools.append(p)
            if spoofed_filtered > 0:
                unknowns.append(f"Filtered {spoofed_filtered} anomalous DEX pool(s) with anomalous reserve/volume ratios (>$100M spoofed TVL or <$1k drained liquidity).")
            if not pools:
                pools = raw_pools

            if pools:
                arms_status["liquidity"] = "ok"
                top5 = pools[:5]
                combined_liq = sum(_to_float((p.get("attributes") or {}).get("reserve_in_usd")) or 0.0 for p in top5)
                metrics["top5_liquidity_usd"] = combined_liq
                f_liq = add_fact(
                    "liquidity",
                    f"Top {len(top5)} pools combined liquidity",
                    round(combined_liq, 2),
                    _fmt_usd(combined_liq),
                    f"GET {ep_pools}",
                    computed=True,
                    formula=f"sum(reserve_in_usd of top {len(top5)} pools)",
                    fetched_at=res_pools["fetched_at"],
                )

                primary = top5[0]
                p_attrs = primary.get("attributes") or {}
                primary_dex = ((primary.get("relationships") or {}).get("dex") or {}).get("data", {}).get("id", "unknown")
                primary_liq = _to_float(p_attrs.get("reserve_in_usd")) or 0.0
                primary_h24_chg = _to_float((p_attrs.get("price_change_percentage") or {}).get("h24"))
                tx_h24 = (p_attrs.get("transactions") or {}).get("h24") or {}
                buys = int(tx_h24.get("buys") or 0)
                sells = int(tx_h24.get("sells") or 0)

                add_fact("liquidity", f"Primary pool liquidity ({primary_dex})", round(primary_liq, 2), _fmt_usd(primary_liq), f"GET {ep_pools}", fetched_at=res_pools["fetched_at"])
                if primary_h24_chg is not None:
                    metrics["price_change_24h_pct"] = round(primary_h24_chg, 2)
                    add_fact("liquidity", "Primary pool 24h price change", round(primary_h24_chg, 2), f"{primary_h24_chg:+.2f}%", f"GET {ep_pools}", fetched_at=res_pools["fetched_at"])
                if buys + sells > 0:
                    buy_share = (buys / (buys + sells)) * 100.0
                    add_fact(
                        "liquidity",
                        "Primary pool 24h buy transaction share",
                        round(buy_share, 1),
                        f"{buy_share:.1f}% ({buys:,} buys / {sells:,} sells)",
                        f"GET {ep_pools}",
                        computed=True,
                        formula="buys / (buys + sells) * 100",
                        fetched_at=res_pools["fetched_at"],
                    )

                created_str = p_attrs.get("pool_created_at")
                if created_str:
                    try:
                        created_dt = datetime.fromisoformat(created_str.replace("Z", "+00:00"))
                        age_hours = (datetime.now(timezone.utc) - created_dt).total_seconds() / 3600.0
                        metrics["primary_pool_age_hours"] = round(age_hours, 1)
                        age_disp = f"{age_hours / 24:.1f} days" if age_hours >= 48 else f"{age_hours:.1f} hours"
                        add_fact("liquidity", "Primary pool age", round(age_hours, 1), age_disp, f"GET {ep_pools}", computed=True, formula="now_utc - pool_created_at", fetched_at=res_pools["fetched_at"])
                    except ValueError:
                        unknowns.append("Primary pool creation timestamp could not be parsed.")

                vol_24h = metrics.get("volume_24h_usd")
                if vol_24h is not None and combined_liq > 0:
                    ratio = vol_24h / combined_liq
                    metrics["vol_to_liq_ratio"] = round(ratio, 2)
                    add_fact(
                        "liquidity",
                        "24h Volume / Top-5 Liquidity ratio",
                        round(ratio, 2),
                        f"{ratio:.2f}x",
                        f"Calculated from {f_liq} and 24h volume",
                        computed=True,
                        formula="volume_24h_usd / top5_liquidity_usd",
                    )

                for p in top5:
                    pa = p.get("attributes") or {}
                    top_pools_summary.append({
                        "name": pa.get("name"),
                        "dex": ((p.get("relationships") or {}).get("dex") or {}).get("data", {}).get("id"),
                        "reserve_usd": _to_float(pa.get("reserve_in_usd")),
                        "volume_24h_usd": _to_float((pa.get("volume_usd") or {}).get("h24")),
                        "created_at": pa.get("pool_created_at"),
                    })
            else:
                arms_status["liquidity"] = "empty"
                unknowns.append("No active DEX pools returned for this token on Solana.")
        else:
            arms_status["liquidity"] = f"error: {res_pools['error']}"
            unknowns.append(f"Liquidity arm failed ({res_pools['error']}).")

        # --- Arm 4: Top Holders (Analyst+) ---
        ep_holders = f"/onchain/networks/{self.NETWORK}/tokens/{token_address}/top_holders"
        res_holders = self.client.get(ep_holders, params={"holders": "20"}, ttl_seconds=600)

        if res_holders["ok"]:
            holders_list = ((res_holders["data"].get("data") or {}).get("attributes") or {}).get("holders") or []
            if holders_list:
                arms_status["holders"] = "ok"
                top10 = holders_list[:10]
                top10_total = sum(_to_float(h.get("percentage")) or 0.0 for h in top10)

                tagged_keywords = ("exchange", "pool", "vault", "treasury", "raydium", "orca", "meteora", "binance", "coinbase", "okx", "bybit", "kraken", "burn", "dead")
                untagged_pct = 0.0
                tagged_count = 0
                for h in top10:
                    label = str(h.get("label") or h.get("wallet_tag") or "").lower()
                    pct = _to_float(h.get("percentage")) or 0.0
                    is_generic = not label or label.startswith("wallet ")
                    if not is_generic and any(k in label for k in tagged_keywords):
                        tagged_count += 1
                    else:
                        untagged_pct += pct

                metrics["top10_total_pct"] = round(top10_total, 2)
                metrics["top10_untagged_pct"] = round(untagged_pct, 2)
                if is_native_sol:
                    unknowns.append("Top-holders data reflects Wrapped SOL (WSOL) DEX/protocol custody accounts, not native L1 SOL validator/wallet supply distribution.")
                elif tagged_count == 0:
                    unknowns.append("Top-holders beta endpoint returned 0 labeled CEX/LP/vault tags among top 10 wallets; untagged share equals total top-10 share and may include unlabeled protocol or exchange custody wallets.")

                add_fact("holders", "Top 10 holders combined share", round(top10_total, 2), f"{top10_total:.2f}%", f"GET {ep_holders}", computed=True, formula="sum(percentage of ranks 1..10)", fetched_at=res_holders["fetched_at"])
                add_fact(
                    "holders",
                    f"Top 10 untagged wallets share (excluding {tagged_count} labeled CEX/LP/vault wallets)",
                    round(untagged_pct, 2),
                    f"{untagged_pct:.2f}%",
                    f"GET {ep_holders}",
                    computed=True,
                    formula="sum(percentage of top 10 wallets without known CEX/LP/vault labels)",
                    fetched_at=res_holders["fetched_at"],
                )
            else:
                arms_status["holders"] = "empty"
                unknowns.append("Top holders endpoint returned an empty list (Beta coverage limitation).")
        else:
            arms_status["holders"] = f"error: {res_holders['error']}"
            unknowns.append(f"Top holders arm failed ({res_holders['error']}).")

        # --- Arm 5: 30-Day Price & Volume Behavior (Native SOL market_chart or Onchain OHLCV) ---
        used_native_chart = False
        if is_native_sol:
            ep_mc = "/coins/solana/market_chart"
            res_mc = self.client.get(ep_mc, params={"vs_currency": "usd", "days": 30, "interval": "daily"}, ttl_seconds=900)
            if res_mc["ok"]:
                mc = res_mc["data"] or {}
                p_pts = mc.get("prices") or []
                v_pts = mc.get("total_volumes") or []
                vol_by_day = {datetime.fromtimestamp(int(v[0]) / 1000, tz=timezone.utc).strftime("%Y-%m-%d"): float(v[1]) for v in v_pts if len(v) >= 2}
                seen_days: set[str] = set()
                for pt in p_pts:
                    if len(pt) < 2:
                        continue
                    dstr = datetime.fromtimestamp(int(pt[0]) / 1000, tz=timezone.utc).strftime("%Y-%m-%d")
                    if dstr in seen_days:
                        continue
                    seen_days.add(dstr)
                    px = float(pt[1])
                    ohlcv_series.append({
                        "date": dstr,
                        "open": px,
                        "high": px,
                        "low": px,
                        "close": px,
                        "volume_usd": vol_by_day.get(dstr, 0.0),
                    })
                if len(ohlcv_series) >= 5:
                    used_native_chart = True
                    arms_status["ohlcv"] = "ok"
                    closes = [d["close"] for d in ohlcv_series]
                    vols = [d["volume_usd"] for d in ohlcv_series if d["volume_usd"] > 0]
                    high_30d, low_30d = max(closes), min(closes)
                    latest_close = closes[-1]
                    drawdown_pct = ((latest_close - high_30d) / high_30d) * 100.0 if high_30d > 0 else 0.0
                    med_vol = median(vols) if vols else 0.0
                    lumpiness = (max(vols) / med_vol) if (vols and med_vol > 0) else 0.0
                    n_d = len(ohlcv_series)
                    add_fact("ohlcv", f"{n_d}-day Native SOL high close", high_30d, _fmt_usd(high_30d), f"GET {ep_mc}", computed=True, formula="max(daily_close)", fetched_at=res_mc["fetched_at"])
                    add_fact("ohlcv", f"{n_d}-day Native SOL low close", low_30d, _fmt_usd(low_30d), f"GET {ep_mc}", computed=True, formula="min(daily_close)", fetched_at=res_mc["fetched_at"])
                    add_fact("ohlcv", f"Drawdown from {n_d}-day high", round(drawdown_pct, 2), f"{drawdown_pct:.2f}%", f"GET {ep_mc}", computed=True, formula="(latest_close - period_high) / period_high * 100", fetched_at=res_mc["fetched_at"])
                    if med_vol > 0:
                        add_fact("ohlcv", "Peak-to-median daily volume ratio (lumpiness)", round(lumpiness, 2), f"{lumpiness:.2f}x", f"GET {ep_mc}", computed=True, formula="max(daily_vol) / median(daily_vol)", fetched_at=res_mc["fetched_at"])

        ep_ohlcv = f"/onchain/networks/{self.NETWORK}/tokens/{token_address}/ohlcv/day"
        res_ohlcv = {"ok": False, "error": "skipped"} if used_native_chart else self.client.get(ep_ohlcv, params={"limit": 30}, ttl_seconds=900)

        if used_native_chart:
            pass
        elif res_ohlcv["ok"]:
            candles = ((res_ohlcv["data"].get("data") or {}).get("attributes") or {}).get("ohlcv_list") or []
            if candles:
                arms_status["ohlcv"] = "ok"
                valid_candles = [c for c in candles if len(c) >= 6]
                highs = [float(c[2]) for c in valid_candles]
                lows = [float(c[3]) for c in valid_candles]
                vols = [float(c[5]) for c in valid_candles]
                latest_close = float(valid_candles[0][4])

                # Store ascending chronological series for DefiLlama-style SVG charts (0 extra API calls)
                for c in reversed(valid_candles):
                    dt_str = datetime.fromtimestamp(int(c[0]), tz=timezone.utc).strftime("%Y-%m-%d")
                    ohlcv_series.append({
                        "date": dt_str,
                        "open": float(c[1]),
                        "high": float(c[2]),
                        "low": float(c[3]),
                        "close": float(c[4]),
                        "volume_usd": float(c[5]),
                    })

                high_30d = max(highs)
                low_30d = min(lows)
                drawdown_pct = ((latest_close - high_30d) / high_30d) * 100.0 if high_30d > 0 else 0.0
                med_vol = median(vols) if vols else 0.0
                max_vol = max(vols) if vols else 0.0
                lumpiness = (max_vol / med_vol) if med_vol > 0 else 0.0

                add_fact("ohlcv", f"{len(valid_candles)}-day high price", high_30d, _fmt_usd(high_30d), f"GET {ep_ohlcv}", computed=True, formula="max(candle.high)", fetched_at=res_ohlcv["fetched_at"])
                add_fact("ohlcv", f"{len(valid_candles)}-day low price", low_30d, _fmt_usd(low_30d), f"GET {ep_ohlcv}", computed=True, formula="min(candle.low)", fetched_at=res_ohlcv["fetched_at"])
                add_fact("ohlcv", f"Drawdown from {len(valid_candles)}-day high", round(drawdown_pct, 2), f"{drawdown_pct:.2f}%", f"GET {ep_ohlcv}", computed=True, formula="(latest_close - period_high) / period_high * 100", fetched_at=res_ohlcv["fetched_at"])
                if med_vol > 0:
                    add_fact("ohlcv", "Peak-to-median daily volume ratio (lumpiness)", round(lumpiness, 2), f"{lumpiness:.2f}x", f"GET {ep_ohlcv}", computed=True, formula="max(daily_vol) / median(daily_vol)", fetched_at=res_ohlcv["fetched_at"])
            else:
                arms_status["ohlcv"] = "empty"
                unknowns.append("No daily OHLCV candles returned for this token.")
        else:
            arms_status["ohlcv"] = f"error: {res_ohlcv['error']}"
            unknowns.append(f"OHLCV arm failed ({res_ohlcv['error']}).")

        # --- Arm 6: Context (Coin Insights & News, conditional on coin_id) ---
        if coin_id:
            res_ins = self.client.get("/insights", params={"coin_id": coin_id, "per_page": 5}, ttl_seconds=1800)
            res_news = self.client.get("/news", params={"coin_id": coin_id, "per_page": 5}, ttl_seconds=1800)

            ins_items = _extract_list(res_ins["data"]) if res_ins["ok"] else []
            news_items = _extract_list(res_news["data"]) if res_news["ok"] else []

            context_items["insights"] = [
                {"title": i.get("title"), "description": i.get("description"), "posted_at": i.get("posted_at")}
                for i in ins_items[:5]
            ]
            context_items["news"] = [
                {"title": n.get("title"), "source": n.get("source_name"), "url": n.get("url"), "posted_at": n.get("posted_at")}
                for n in news_items[:5]
            ]

            if res_ins["ok"] or res_news["ok"]:
                arms_status["context"] = "ok"
                add_fact("context", "Matched CoinGecko AI insights", len(context_items["insights"]), str(len(context_items["insights"])), f"GET /insights?coin_id={coin_id}")
                add_fact("context", "Matched CoinGecko news articles", len(context_items["news"]), str(len(context_items["news"])), f"GET /news?coin_id={coin_id}")
                if not context_items["insights"]:
                    unknowns.append(f"No CoinGecko AI Insights found for coin_id '{coin_id}'.")
                if not context_items["news"]:
                    unknowns.append(f"No CoinGecko News articles found for coin_id '{coin_id}'.")
            else:
                arms_status["context"] = "error"
                unknowns.append("Both Coin Insights and News endpoints failed.")
        else:
            arms_status["context"] = "skipped_no_coin_id"
            unknowns.append("Token has no linked coingecko_coin_id; Coin Insights and News arms were skipped.")

        # --- Arm 7: Live Solana Mainnet RPC Security + Jupiter Pre-Trade Quote Guard ---
        rpc_res = fetch_solana_mint_security(token_address)
        jup_res = fetch_jupiter_swap_quote(token_address, input_usdc=quote_usdc)
        sol_ok_parts = 0

        if rpc_res["ok"]:
            sol_ok_parts += 1
            metrics["mint_authority_active"] = rpc_res["mint_authority_active"]
            metrics["freeze_authority_active"] = rpc_res["freeze_authority_active"]
            metrics["decimals"] = rpc_res["decimals"]
            solana_execution["rpc_standard"] = rpc_res["token_standard"]
            solana_execution["mint_authority_active"] = rpc_res["mint_authority_active"]
            solana_execution["freeze_authority_active"] = rpc_res["freeze_authority_active"]

            add_fact("solana", "On-chain token program standard", rpc_res["token_standard"], rpc_res["token_standard"], "Solana RPC getAccountInfo (jsonParsed)", fetched_at=rpc_res["fetched_at"])
            add_fact("solana", "On-chain mintAuthority status", str(rpc_res["mint_authority_active"]), "ACTIVE (Risk)" if rpc_res["mint_authority_active"] else "Revoked (null)", "Solana RPC getAccountInfo (jsonParsed)", fetched_at=rpc_res["fetched_at"])
            add_fact("solana", "On-chain freezeAuthority status", str(rpc_res["freeze_authority_active"]), "ACTIVE (Risk)" if rpc_res["freeze_authority_active"] else "Revoked (null)", "Solana RPC getAccountInfo (jsonParsed)", fetched_at=rpc_res["fetched_at"])
            if rpc_res.get("extensions"):
                unknowns.append(f"Token-2022 extensions detected on-chain: {', '.join(rpc_res['extensions'])}.")
        else:
            unknowns.append(f"Solana RPC mint security check failed ({rpc_res['error']}).")

        if jup_res["ok"] and metrics.get("decimals") is not None:
            sol_ok_parts += 1
            tokens_out = jup_res["out_amount_raw"] / (10 ** int(metrics["decimals"]))
            if tokens_out > 0:
                exec_price = jup_res["input_usdc"] / tokens_out
                metrics["jupiter_exec_price_usd"] = exec_price
                solana_execution["router"] = jup_res["router"]
                solana_execution["quote_source"] = jup_res["source"]
                solana_execution["swap_url"] = jup_res["swap_url"]

                f_jup = add_fact(
                    "solana",
                    f"Jupiter executable price for ${int(jup_res['input_usdc']):,} USDC buy ({jup_res['router']})",
                    round(exec_price, 6),
                    _fmt_usd(exec_price),
                    jup_res["source"],
                    computed=True,
                    formula=f"{int(jup_res['input_usdc'])}_usdc / (outAmount / 10^decimals)",
                    fetched_at=jup_res["fetched_at"],
                )

                cg_price = metrics.get("price_usd")
                if cg_price and cg_price > 0:
                    gap_pct = ((exec_price - cg_price) / cg_price) * 100.0
                    metrics["jupiter_price_gap_pct"] = round(gap_pct, 2)
                    add_fact(
                        "solana",
                        "Jupiter quote vs CoinGecko spot price gap",
                        round(gap_pct, 2),
                        f"{gap_pct:+.2f}%",
                        f"Calculated from {f_jup} and {f_price_id or 'spot price'}",
                        computed=True,
                        formula="(jupiter_exec_price - cg_spot_price) / cg_spot_price * 100",
                        fetched_at=jup_res["fetched_at"],
                    )
                if jup_res.get("price_impact_pct") is not None:
                    pi = float(jup_res["price_impact_pct"])
                    metrics["jupiter_price_impact_pct"] = round(pi, 4)
                    add_fact("solana", f"Jupiter reported price impact (${int(jup_res['input_usdc']):,} buy)", round(pi, 4), f"{pi:.4f}%", jup_res["source"], fetched_at=jup_res["fetched_at"])
        elif not jup_res.get("skipped"):
            metrics["jupiter_quote_failed"] = True
            unknowns.append(f"Jupiter live swap quote unavailable ({jup_res['error']}); Pre-Trade Guard capped at CAUTION.")

        arms_status["solana"] = "ok" if sol_ok_parts > 0 else "error"

        ok_arms = sum(1 for v in arms_status.values() if v == "ok")
        return {
            "meta": {
                "agent": "Dana",
                "network": self.NETWORK,
                "token_address": token_address,
                "name": token_name,
                "symbol": token_symbol,
                "coingecko_coin_id": coin_id,
                "is_native_sol_dual": is_native_sol,
                "native_sol_note": native_sol_note,
                "as_of_utc": as_of,
                "arms_active": f"{ok_arms}/{len(arms_status)}",
                "arms_status": arms_status,
            },
            "metrics_internal": metrics,
            "solana_execution": solana_execution,
            "facts": facts,
            "top_pools": top_pools_summary,
            "ohlcv_series": ohlcv_series,
            "context": context_items,
            "unknowns": unknowns,
        }





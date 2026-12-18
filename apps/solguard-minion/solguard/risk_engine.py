from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml


def evaluate_risk(ledger: dict[str, Any], rules_path: str = "config/risk_rules.yaml") -> dict[str, Any]:
    cfg = yaml.safe_load(Path(rules_path).read_text(encoding="utf-8"))
    rules = cfg["rules"]
    levels = cfg["levels"]
    m = ledger.get("metrics_internal") or {}
    is_native_sol = bool((ledger.get("meta") or {}).get("is_native_sol_dual"))

    score = 0
    hard_block_reasons: list[str] = []
    caution_reasons: list[str] = []
    evaluated: list[dict[str, Any]] = []

    def record(rule_id: str, status: str, actual: str, threshold: str, points: int, desc: str) -> None:
        nonlocal score
        if status == "TRIGGERED":
            score += points
        evaluated.append({
            "rule": rule_id,
            "status": status,
            "actual": actual,
            "threshold": threshold,
            "points_added": points if status == "TRIGGERED" else 0,
            "description": desc,
        })

    # 1. Liquidity depth
    liq = m.get("top5_liquidity_usd")
    if liq is not None:
        crit = rules["low_liquidity_critical"]
        warn = rules["low_liquidity_warn"]
        if liq < crit["threshold_usd"]:
            record("low_liquidity_critical", "TRIGGERED", f"${liq:,.0f}", f"< ${crit['threshold_usd']:,}", crit["points"], crit["description"])
            hard_block_reasons.append("Liquidity below $50k")
        elif liq < warn["threshold_usd"]:
            record("low_liquidity_warn", "TRIGGERED", f"${liq:,.0f}", f"< ${warn['threshold_usd']:,}", warn["points"], warn["description"])
        else:
            record("liquidity_depth", "PASS", f"${liq:,.0f}", f">= ${warn['threshold_usd']:,}", 0, "Top-5 pool liquidity above warning threshold")

    # 2. Holder concentration (exempt WSOL wrapped custody pools from whale penalty)
    conc = m.get("top10_untagged_pct", m.get("info_top10_pct"))
    if is_native_sol and conc is not None:
        record("holder_concentration_wsol", "PASS", f"{conc:.2f}% (WSOL pools)", "Exempt (Native SOL wrapper)", 0, "WSOL top holders reflect DEX liquidity vaults, not native SOL L1 distribution")
    elif conc is not None:
        crit = rules["holder_concentration_critical"]
        warn = rules["holder_concentration_warn"]
        if conc > crit["threshold_pct"]:
            record("holder_concentration_critical", "TRIGGERED", f"{conc:.2f}%", f"> {crit['threshold_pct']}%", crit["points"], crit["description"])
        elif conc > warn["threshold_pct"]:
            record("holder_concentration_warn", "TRIGGERED", f"{conc:.2f}%", f"> {warn['threshold_pct']}%", warn["points"], warn["description"])
        else:
            record("holder_concentration", "PASS", f"{conc:.2f}%", f"<= {warn['threshold_pct']}%", 0, "Top 10 untagged concentration within normal bounds")

    # 3. Primary pool age
    age_h = m.get("primary_pool_age_hours")
    if age_h is not None:
        r = rules["young_top_pool"]
        status = "TRIGGERED" if age_h < r["threshold_hours"] else "PASS"
        record("young_top_pool", status, f"{age_h:.1f}h", f"< {r['threshold_hours']}h", r["points"], r["description"])

    # 4. Volume / Liquidity ratio (exempt WSOL since it is the quote asset across thousands of pools)
    vlr = m.get("vol_to_liq_ratio")
    if is_native_sol and vlr is not None:
        record("vol_liq_ratio_wsol", "PASS", f"{vlr:.2f}x (all WSOL pools)", "Exempt (Native quote asset)", 0, "WSOL aggregate DEX volume spans thousands of pairs beyond top-5 pools")
    elif vlr is not None:
        r = rules["abnormal_vol_liq_ratio"]
        status = "TRIGGERED" if vlr > r["threshold_ratio"] else "PASS"
        record("abnormal_vol_liq_ratio", status, f"{vlr:.2f}x", f"> {r['threshold_ratio']}x", r["points"], r["description"])

    # 5. GT score
    gt = m.get("gt_score")
    if gt is not None:
        r = rules["low_gt_score"]
        status = "TRIGGERED" if gt < r["threshold_score"] else "PASS"
        record("low_gt_score", status, f"{gt:.1f}", f"< {r['threshold_score']}", r["points"], r["description"])

    # 6. Unverified Market Cap
    if m.get("market_cap_verified") is False:
        r = rules["unverified_market_cap"]
        record("unverified_market_cap", "TRIGGERED", "null", "verified required", r["points"], r["description"])

    # 7. Solana On-Chain Mint & Freeze Authority
    if "mint_authority_active" in m:
        r = rules["active_mint_authority"]
        active = bool(m["mint_authority_active"])
        record("active_mint_authority", "TRIGGERED" if active else "PASS", "ACTIVE" if active else "Revoked", "Revoked (null)", r["points"], r["description"])
        if active:
            hard_block_reasons.append("On-chain mintAuthority is active")

    if "freeze_authority_active" in m:
        r = rules["active_freeze_authority"]
        active = bool(m["freeze_authority_active"])
        record("active_freeze_authority", "TRIGGERED" if active else "PASS", "ACTIVE" if active else "Revoked", "Revoked (null)", r["points"], r["description"])
        if active:
            hard_block_reasons.append("On-chain freezeAuthority is active")

    # 8. Jupiter Live Swap Price Gap (separates $1k trade price impact from unexplained quote discrepancy)
    gap = m.get("jupiter_price_gap_pct")
    pi = m.get("jupiter_price_impact_pct")
    if m.get("jupiter_quote_failed"):
        record("jupiter_quote_unavailable", "WARN", "Unavailable", "Live quote required for ALLOW", 0, "Jupiter quote endpoint unreachable; guard cannot confirm ALLOW")
        caution_reasons.append("Jupiter live quote unavailable")
    elif gap is not None:
        abs_gap = abs(float(gap))
        abs_pi = abs(float(pi)) if pi is not None else 0.0
        net_gap = max(0.0, abs_gap - abs_pi)
        crit = rules["jupiter_price_gap_critical"]
        warn = rules["jupiter_price_gap_warn"]
        impact_note = f" (impact {float(pi):.2f}%)" if pi is not None else ""

        if net_gap > crit["threshold_pct"]:
            record("jupiter_price_gap_critical", "TRIGGERED", f"{gap:+.2f}%{impact_note}", f"net gap > {crit['threshold_pct']}%", crit["points"], crit["description"])
            hard_block_reasons.append(f"Unexplained Jupiter quote gap {net_gap:.2f}% exceeds {crit['threshold_pct']}%")
        elif abs_pi > crit["threshold_pct"]:
            record("jupiter_high_price_impact", "TRIGGERED", f"impact {float(pi):.2f}% (gap {gap:+.2f}%)", f"<= {crit['threshold_pct']}% for $1k buy", warn["points"], "High $1,000 trade price impact in thin liquidity (not necessarily price manipulation)")
            caution_reasons.append(f"High $1k Jupiter price impact ({abs_pi:.2f}%)")
        elif abs_gap > warn["threshold_pct"]:
            record("jupiter_price_gap_warn", "TRIGGERED", f"{gap:+.2f}%{impact_note}", f"> {warn['threshold_pct']}%", warn["points"], warn["description"])
            caution_reasons.append(f"Jupiter quote gap {gap:+.2f}% exceeds {warn['threshold_pct']}%")
        else:
            record("jupiter_price_gap", "PASS", f"{gap:+.2f}%{impact_note}", f"<= {warn['threshold_pct']}%", 0, "Executable Jupiter quote aligns with CoinGecko spot")

    score = min(score, 100)
    if score <= levels["low_max"]:
        level = "LOW"
    elif score <= levels["moderate_max"]:
        level = "MODERATE"
    elif score <= levels["high_max"]:
        level = "HIGH"
    else:
        level = "CRITICAL"

    if hard_block_reasons or score > levels["moderate_max"]:
        guard = "BLOCK"
    elif score > levels["low_max"] or caution_reasons:
        guard = "CAUTION"
    else:
        guard = "ALLOW"

    return {
        "score": score,
        "level": level,
        "execution_guard": guard,
        "block_reasons": hard_block_reasons,
        "caution_reasons": caution_reasons,
        "rules_version": cfg["version"],
        "rules_evaluated": evaluated,
    }

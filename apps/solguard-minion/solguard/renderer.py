from __future__ import annotations

from typing import Any


def _fmt_pool_usd(val: float | None) -> str:
    if val is None:
        return "N/A"
    if val >= 1_000_000_000:
        return f"${val / 1_000_000_000:.2f}B"
    if val >= 1_000_000:
        return f"${val / 1_000_000:.2f}M"
    if val >= 1_000:
        return f"${val / 1_000:.2f}K"
    return f"${val:.2f}"


def _build_deterministic_narrative(ledger: dict[str, Any]) -> str:
    meta = ledger["meta"]
    rc = ledger["risk_card"]
    facts = ledger.get("facts", [])
    by_arm: dict[str, list[dict[str, Any]]] = {}
    for f in facts:
        by_arm.setdefault(f["arm"], []).append(f)

    def first_fact(arm: str, keyword: str) -> str | None:
        for f in by_arm.get(arm, []):
            if keyword.lower() in f["label"].lower():
                return f"{f['display']} [{f['id']}]"
        return None

    price = first_fact("market", "spot price") or "N/A"
    liq = first_fact("liquidity", "combined liquidity") or "N/A"
    vol = first_fact("market", "24h dex volume") or "N/A"
    untagged = first_fact("holders", "untagged")
    guard = rc.get("execution_guard", "CAUTION")

    lines: list[str] = []
    lines.append("## Bottom line")
    bottom = (
        f"**{meta['name']} ({meta['symbol']})** on Solana currently trades at {price} with {vol} in 24h DEX volume "
        f"across {liq} of top-pool liquidity. SolGuard Minion's deterministic risk engine scores this token **{rc['score']}/100 ({rc['level']}) [RISK]** "
        f"(Execution Guard: **{guard}**) with {meta['arms_active']} data arms active."
    )
    if untagged:
        bottom += f" Top 10 untagged wallets hold {untagged} of supply."
    lines.append(bottom)
    lines.append("")

    lines.append("## Market, Liquidity & Holder Analysis")
    for arm_key, title in [
        ("market", "Market"),
        ("liquidity", "Liquidity & Pools"),
        ("holders", "Holders"),
        ("ohlcv", "30-Day Price & Volume Behavior"),
        ("solana", "Solana On-Chain Security & Jupiter Quote"),
    ]:
        arm_facts = by_arm.get(arm_key, [])
        if not arm_facts:
            lines.append(f"- **{title}:** No verified metrics returned by this arm.")
        else:
            joined = "; ".join(f"{f['label']}: **{f['display']}** [{f['id']}]" for f in arm_facts)
            lines.append(f"- **{title}:** {joined}.")
    lines.append("")

    lines.append("## Context & Recent Signals")
    ctx = ledger.get("context") or {}
    insights = ctx.get("insights") or []
    news = ctx.get("news") or []
    if insights:
        for idx, item in enumerate(insights[:3], start=1):
            title = item.get("title") or "Insight"
            desc = (item.get("description") or "").strip()
            lines.append(f"- **CoinGecko AI Insight [I{idx:02d}]:** {title}" + (f" — {desc[:220]}" if desc else ""))
    else:
        lines.append("- **CoinGecko AI Insights:** None returned for this token.")

    if news:
        for idx, item in enumerate(news[:3], start=1):
            src = item.get("source") or "Source"
            lines.append(f"- **News [N{idx:02d}] ({src}):** {item.get('title')}")
    else:
        lines.append("- **News:** No recent CoinGecko news articles matched this token.")
    lines.append("")

    lines.append("## Risks and Unknowns")
    for u in ledger.get("unknowns", []):
        lines.append(f"- {u}")
    if not ledger.get("unknowns"):
        lines.append("- No explicit unknowns logged during collection.")

    return "\n".join(lines)


def render_markdown_report(ledger: dict[str, Any], write_result: dict[str, Any]) -> str:
    meta = ledger["meta"]
    rc = ledger["risk_card"]
    facts = ledger.get("facts", [])
    ver = write_result["verification"]
    provider = write_result["provider"]
    guard = rc.get("execution_guard", "CAUTION")
    swap_url = (ledger.get("solana_execution") or {}).get("swap_url")

    narrative = write_result["narrative"] or _build_deterministic_narrative(ledger)
    if write_result["narrative"]:
        ver_badge = f"VERIFIED ({ver['verified_numbers']}/{ver['checked_numbers']} numeric claims grounded)"
    else:
        ver_badge = "DETERMINISTIC GROUNDED TEMPLATE (100% code-generated)"

    out: list[str] = []
    out.append(f"# SolGuard Minion Audit: {meta['name']} ({meta['symbol']}) on Solana")
    out.append("")
    out.append(
        f"> **As of:** `{meta['as_of_utc']}` | **Mint:** `{meta['token_address']}` | "
        f"**Arms Active:** `{meta['arms_active']}` | **Risk:** `{rc['score']}/100 ({rc['level']})` | "
        f"**Execution Guard:** `{guard}`  \n"
        f"> **Writer:** `{provider}` | **Grounding Audit:** `{ver_badge}` | "
        f"**Data Attribution:** Powered by [CoinGecko API](https://www.coingecko.com/en/api)"
    )
    out.append("")
    if guard == "BLOCK":
        reasons = ", ".join(rc.get("block_reasons") or ["Elevated deterministic risk score"])
        out.append(f"> **PRE-TRADE GUARD: BLOCKED** — {reasons}. Swap action suppressed.")
        out.append("")
    elif swap_url:
        out.append(f"> **PRE-TRADE GUARD: {guard}** — Live Jupiter quote verified on Solana. [Open Swap on Jupiter]({swap_url})")
        out.append("")

    out.append(narrative.strip())
    out.append("")

    if write_result["narrative"] and ledger.get("unknowns"):
        out.append("### Logged Unknowns & Coverage Boundaries (System Audit)")
        for u in ledger["unknowns"]:
            out.append(f"- {u}")
        out.append("")

    out.append("## 1. Verified Snapshot (Code-Rendered)")
    out.append("")
    out.append("| ID | Arm | Metric | Value | Source Type |")
    out.append("| :--- | :--- | :--- | :--- | :--- |")
    for f in facts:
        stype = "Calculated" if f.get("computed") else "Direct API"
        out.append(f"| `[{f['id']}]` | {f['arm']} | {f['label']} | **{f['display']}** | {stype} |")
    out.append("")

    out.append(f"## 2. Rule-Based Risk Card — {rc['score']}/100 ({rc['level']}) | Guard: {guard}")
    out.append("")
    out.append(f"Ruleset version: `{rc['rules_version']}` (defined transparently in `config/risk_rules.yaml`, zero LLM scoring).")
    out.append("")
    out.append("| Rule | Status | Actual | Threshold | Points |")
    out.append("| :--- | :---: | :--- | :--- | :---: |")
    for r in rc.get("rules_evaluated", []):
        out.append(f"| {r['rule']} | **{r['status']}** | {r['actual']} | {r['threshold']} | +{r['points_added']} |")
    out.append("")

    pools = ledger.get("top_pools") or []
    if pools:
        out.append("## 3. Top Solana Liquidity Pools")
        out.append("")
        out.append("| Pool | DEX | Liquidity (USD) | 24h Volume | Created (UTC) |")
        out.append("| :--- | :--- | :---: | :---: | :--- |")
        for p in pools:
            created = str(p.get("created_at") or "N/A")[:10]
            out.append(
                f"| {p.get('name') or 'N/A'} | {p.get('dex') or 'N/A'} | "
                f"{_fmt_pool_usd(p.get('reserve_usd'))} | {_fmt_pool_usd(p.get('volume_24h_usd'))} | {created} |"
            )
        out.append("")

    out.append("## 4. Agent Execution & Verifier Trace")
    out.append("")
    for step in write_result.get("trace", []):
        out.append(f"- {step}")
    out.append("")

    out.append("## Sources & Audit Footnotes")
    out.append("")
    for f in facts:
        formula_note = f" | Formula: `{f['formula']}`" if f.get("formula") else ""
        out.append(
            f"- **[{f['id']}]** {f['label']} = `{f['display']}` (raw: `{f['raw_value']}`) — "
            f"`{f['source']}`{formula_note} (as of `{f['fetched_at']}`)"
        )

    ctx = ledger.get("context") or {}
    for idx, item in enumerate(ctx.get("insights") or [], start=1):
        out.append(f"- **[I{idx:02d}]** CoinGecko AI Insight: {item.get('title')} (posted `{item.get('posted_at')}`)")
    for idx, item in enumerate(ctx.get("news") or [], start=1):
        out.append(f"- **[N{idx:02d}]** News ({item.get('source')}): {item.get('title')} — {item.get('url') or ''}")

    out.append("")
    out.append("---")
    out.append(
        "*Data powered by [CoinGecko API](https://www.coingecko.com/en/api). "
        "On-chain security verified via Solana Mainnet RPC; live swap quotes via Jupiter. Not financial advice; DYOR.*"
    )
    return "\n".join(out) + "\n"


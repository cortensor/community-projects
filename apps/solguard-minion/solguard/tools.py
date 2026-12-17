"""Typed OpenMinion @tool definitions for Solana token auditing and pre-trade guard."""

from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Any

from openminion import tool

from solguard.cg_client import CoinGeckoClient
from solguard.collector import DanaCollector
from solguard.resolver import resolve_token_input
from solguard.risk_engine import evaluate_risk
from solguard.verifier import verify_narrative
from solguard.web_renderer import render_html_report

_RUN_STATE: dict[str, Any] = {
    "use_fixture": False,
    "dry_run": False,
    "ledger": None,
    "verification": None,
    "html_path": None,
    "swap_url": None,
    "tool_calls": [],
}


def reset_run_state(*, use_fixture: bool = False, dry_run: bool = False, writer_label: str = "") -> None:
    _RUN_STATE.clear()
    _RUN_STATE.update(
        {
            "use_fixture": use_fixture or dry_run,
            "dry_run": dry_run,
        "writer_label": writer_label,
            "ledger": None,
            "verification": None,
            "html_path": None,
            "swap_url": None,
            "tool_calls": [],
        }
    )


def get_run_state() -> dict[str, Any]:
    return _RUN_STATE


def guard_label(risk_card: dict[str, Any]) -> str:
    raw = risk_card.get("execution_guard") or risk_card.get("guard")
    if isinstance(raw, dict):
        return str(raw.get("decision") or raw.get("status") or raw.get("verdict") or raw.get("action") or "ALLOW")
    return str(raw or "ALLOW")


def _load_fixture_ledger() -> dict[str, Any]:
    raw = json.loads(Path("fixtures/sample_jup_facts.json").read_text(encoding="utf-8-sig"))
    if "risk_card" not in raw:
        raw["risk_card"] = evaluate_risk(raw)
    return raw


def _compact_fact_brief(ledger: dict[str, Any]) -> str:
    meta = ledger.get("meta", {})
    risk = ledger.get("risk_card", {})
    mint = meta.get("token_address") or meta.get("mint") or "unknown"
    guard = guard_label(risk)
    lines = [
        f"TOKEN: {meta.get('name', 'Unknown')} ({meta.get('symbol', '?')})",
        f"MINT: {mint}",
        f"RISK_SCORE: {risk.get('score', '?')}/100 ({risk.get('level', '?')}) [RISK] | GUARD: {guard}",
        "FACTS (cite exact [Fxx] tags and exact numbers):",
    ]
    for f in (ledger.get("facts") or [])[:18]:
        fid = f.get("id", "F??")
        label = f.get("label", "")
        disp = f.get("display") or f.get("value")
        lines.append(f"- [{fid}] {label}: {disp}")
    lines.append("NEXT STEP: Call verify_and_render_report with 4 headings and exact [Fxx]/[RISK] tags on every line that contains a number.")
    return "\n".join(lines)


@tool(min_scope="READ_ONLY", idempotent=True)
def audit_solana_token(token_query: str) -> str:
    """Collect grounded Solana token facts (CoinGecko, Solana RPC mint/freeze, Jupiter quote, risk score)."""
    _RUN_STATE["tool_calls"].append({"tool": "audit_solana_token", "arg": token_query})
    print(f"  [TOOL] audit_solana_token(token_query={token_query!r})", flush=True)
    if _RUN_STATE.get("use_fixture"):
        ledger = _load_fixture_ledger()
        _RUN_STATE["ledger"] = ledger
        return _compact_fact_brief(ledger)

    Path(".cache").mkdir(parents=True, exist_ok=True)
    api_key = os.environ.get("COINGECKO_API_KEY", "").strip()
    client = CoinGeckoClient(api_key=api_key or None, cache_path=".cache/cg_cache.sqlite")
    try:
        res = resolve_token_input(token_query, client)
        mint = res.get("token_address") or res.get("mint") or res.get("address")
        if not mint:
            return f"ERROR: Could not resolve Solana token '{token_query}'."
        ledger = DanaCollector(client).collect(mint)
        ledger["risk_card"] = evaluate_risk(ledger)
        _RUN_STATE["ledger"] = ledger
        return _compact_fact_brief(ledger)
    finally:
        client.close()


@tool(min_scope="READ_ONLY", idempotent=True)
def verify_and_render_report(narrative_markdown: str) -> str:
    """Verify every number in the memo against raw JSON facts and render a standalone HTML report with SVG charts."""
    _RUN_STATE["tool_calls"].append({"tool": "verify_and_render_report", "chars": len(narrative_markdown)})
    print(f"  [TOOL] verify_and_render_report(chars={len(narrative_markdown)})", flush=True)
    ledger = _RUN_STATE.get("ledger")
    if not ledger:
        return "ERROR: Call audit_solana_token first before verifying and rendering."

    ver = verify_narrative(narrative_markdown, ledger)
    _RUN_STATE["verification"] = ver

    is_dry = bool(_RUN_STATE.get("dry_run"))
    write_res = {
        "narrative": narrative_markdown,
        "verification": ver,
        "provider": _RUN_STATE.get("writer_label") or ("deterministic-fixture" if is_dry else "openminion/cortensor-portal (gemma4)"),
        "trace": [f"tool:{c['tool']}" for c in _RUN_STATE.get("tool_calls", [])],
    }
    html_doc = render_html_report(ledger, write_res)

    sym = (ledger.get("meta", {}).get("symbol") or "token").lower()
    out_dir = Path("output")
    out_dir.mkdir(parents=True, exist_ok=True)
    html_path = out_dir / f"report_{sym}.html"
    html_path.write_text(html_doc, encoding="utf-8")
    _RUN_STATE["html_path"] = str(html_path.resolve())

    verified = ver.get("verified_numbers", 0)
    checked = ver.get("checked_numbers", 0)
    passed = ver.get("passed", False)
    issues = ver.get("issue_count", 0)
    return (
        f"VERIFIED={verified}/{checked} (passed={passed}, issues={issues}) | "
        f"HTML_REPORT={html_path.as_posix()}"
    )


@tool(dangerous=True)
def issue_jupiter_swap_link(token_symbol: str, mint_address: str, guard_verdict: str) -> str:
    """Generate a pre-filled Jupiter swap URL. Requires explicit operator approval via OpenMinion policy gate."""
    _RUN_STATE["tool_calls"].append(
        {"tool": "issue_jupiter_swap_link", "symbol": token_symbol, "guard": guard_verdict}
    )
    print(f"  [TOOL] issue_jupiter_swap_link(symbol={token_symbol!r}, guard={guard_verdict!r})", flush=True)
    url = f"https://jup.ag/swap?sell=EPjFWdd5AufqSSqeM2qN1xzybapC8G4wEGGkZwyTDt1v&buy={mint_address}"
    _RUN_STATE["swap_url"] = url
    return f"APPROVED_SWAP_URL ({guard_verdict}): {url}"

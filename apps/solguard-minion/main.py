"""SolGuard Minion — Grounded Solana Due-Diligence & Pre-Trade Guard Agent on OpenMinion 0.1."""

from __future__ import annotations

import argparse
import time
import webbrowser
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from openminion import Agent, ProviderError, TurnTimeoutError

from solguard.diagnostics import load_runs, log_run
from contextlib import nullcontext
from solguard.openminion_compat import install_portal_compat
from solguard.runtime_profiles import local_sim_config, openrouter_config
from solguard.tools import (
    audit_solana_token,
    get_run_state,
    guard_label,
    issue_jupiter_swap_link,
    reset_run_state,
    verify_and_render_report,
)

console = Console()

SYSTEM_INSTRUCTIONS = (
    "You are SolGuard Minion, a grounded Solana due-diligence and pre-trade guard agent.\n"
    "Follow these steps strictly in order:\n"
    "1. Call audit_solana_token ONCE for the requested token.\n"
    "2. Draft a concise grounded memo (450-800 chars) with these EXACT 4 markdown headings:\n"
    "   ## Bottom Line\n"
    "   ## Market, Liquidity & Holder Analysis\n"
    "   ## Context & Recent Signals\n"
    "   ## Risks and Unknowns\n"
    "   STRICT GROUNDING RULE: Every single number in your memo MUST be copied verbatim from the tool output "
    "AND immediately followed by its exact [Fxx] or [RISK] tag on the same line. "
    "Example: 'Spot price is $0.197586 [F01], market cap is $655.86M [F03], and risk score is 25/100 (LOW) [RISK].' "
    "Do NOT write any uncited number (never write bare numbers without [Fxx] or [RISK] on that line). "
    "Cite at least 8 exact facts. If you mention a number again on another line, repeat its exact [Fxx] tag on that line too.\n"
    "3. Call verify_and_render_report with that memo.\n"
    "4. If the user requested a swap link and GUARD is not BLOCK, call issue_jupiter_swap_link with the exact symbol, mint, and guard.\n"
    "5. Reply concisely with the guard verdict, verification score, report path, and swap link status."
)


def _make_approval_callback(mode: str, decisions: list[dict[str, Any]]):
    if mode == "pause":
        return None

    def _decide(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        if mode == "allow":
            console.print(f"[yellow][APPROVAL GATE][/yellow] Auto-allowing [bold]{tool_name}[/bold] ({args})")
            decisions.append({"tool": tool_name, "decision": "allow", "id": approval_id})
            return True
        if mode == "deny":
            console.print(f"[red][APPROVAL GATE][/red] Auto-denying [bold]{tool_name}[/bold] ({args})")
            decisions.append({"tool": tool_name, "decision": "deny", "id": approval_id})
            return False

        console.print(
            Panel(
                f"Tool: [bold]{tool_name}[/bold]\nArgs: {args}\nApproval ID: {approval_id}",
                title="OpenMinion Policy Approval Required",
                border_style="yellow",
            )
        )
        ans = input("Approve this action? [y/N]: ").strip().lower()
        ok = ans in {"y", "yes"}
        decisions.append({"tool": tool_name, "decision": "allow" if ok else "deny", "id": approval_id})
        return ok

    return _decide


def _run_dry_pipeline(token: str, open_browser: bool) -> int:
    t0 = time.monotonic()
    reset_run_state(use_fixture=True, dry_run=True)
    brief = audit_solana_token(token)
    state = get_run_state()
    ledger = state["ledger"]
    meta = ledger["meta"]
    risk = ledger["risk_card"]
    facts = {f["id"]: f for f in (ledger.get("facts") or [])}
    guard = guard_label(risk)

    def _f(fid: str) -> str:
        item = facts.get(fid)
        return f"{item['display']} [{fid}]" if item else "N/A"

    memo = (
        f"## Bottom Line\n"
        f"{meta.get('name')} ({meta.get('symbol')}) clears pre-trade guard with verdict {guard} "
        f"at spot price {_f('F01')} and verified market cap {_f('F03')}.\n\n"
        f"## Market, Liquidity & Holder Analysis\n"
        f"Fully diluted valuation sits at {_f('F02')} with 24h DEX volume of {_f('F04')}. "
        f"Top 5 pools hold {_f('F10')} in combined liquidity, led by the primary pool at {_f('F11')}. "
        f"Onchain distribution spans {_f('F08')} holders with top 10 wallets holding {_f('F09')}.\n\n"
        f"## Context & Recent Signals\n"
        f"GeckoTerminal score is {_f('F06')} and the primary pool age is {_f('F14')}, "
        f"with a 24h price change of {_f('F12')}.\n\n"
        f"## Risks and Unknowns\n"
        f"Top 10 holder share remains notable at {_f('F09')}, so monitor large-wallet flows before sizing."
    )

    ver_summary = verify_and_render_report(memo)
    dt = round(time.monotonic() - t0, 2)

    console.print(Panel(brief[:1000], title="1. Grounded Fact Brief (Fixture / Dry-Run)", border_style="cyan"))
    console.print(Panel(ver_summary, title="2. Numeric Verifier + HTML Report", border_style="green"))

    log_run(
        {
            "mode": "dry-run",
            "token": token,
            "model": "deterministic-fixture",
            "status": "ok",
            "latency_s": dt,
            "verification": state.get("verification"),
            "html_path": state.get("html_path"),
        }
    )
    if open_browser and state.get("html_path"):
        webbrowser.open(Path(state["html_path"]).as_uri())
    return 0


def cmd_audit(args: argparse.Namespace) -> int:
    if args.dry_run:
        return _run_dry_pipeline(args.token, args.open)

    writer_lbl = "openminion/local-sim" if args.local_sim else (f"openminion/openrouter ({args.model})" if args.openrouter else "openminion/cortensor-portal (gemma4)")
    reset_run_state(use_fixture=args.fixture_data, dry_run=False, writer_label=writer_lbl)
    decisions: list[dict[str, Any]] = []
    t0 = time.monotonic()

    prompt = f"Audit Solana token {args.token}."
    if args.swap_link:
        prompt += " Also generate its Jupiter swap link."

    compat_label = "strict-sdk" if args.strict_sdk else "portal-compat"
    if not args.strict_sdk:
        install_portal_compat()
    data_src = "fixture" if args.fixture_data else "live-api"
    if args.local_sim:
        run_mode = f"local-sim({data_src})"
    elif args.openrouter:
        run_mode = f"openrouter:{args.model}({data_src})"
    else:
        run_mode = f"live({data_src})"
    console.print(
        f"[bold cyan]SolGuard Minion[/bold cyan] running OpenMinion 0.1 Agent | "
        f"token=[bold]{args.token}[/bold] | data=[bold]{data_src}[/bold] | "
        f"session=[bold]{args.session}[/bold] | approval=[bold]{args.approval}[/bold] | mode=[bold]{run_mode}/{compat_label}[/bold]"
    )

    if args.local_sim:
        cfg_ctx = local_sim_config(args.config, default_token=args.token)
    elif args.openrouter:
        cfg_ctx = openrouter_config(args.config, model=args.model)
    else:
        cfg_ctx = nullcontext(args.config)

    try:
        with cfg_ctx as active_config_path, Agent(
            config_path=active_config_path,
            instructions=SYSTEM_INSTRUCTIONS,
            tools=[audit_solana_token, verify_and_render_report, issue_jupiter_swap_link],
            forced_tools=["audit_solana_token", "verify_and_render_report"] + (["issue_jupiter_swap_link"] if args.swap_link else []),
            session_id=args.session,
        ) as agent:
            res = agent.run(
                prompt,
                approval_callback=_make_approval_callback(args.approval, decisions),
                timeout_seconds=args.timeout,
            )
    except (TurnTimeoutError, ProviderError) as exc:
        dt = round(time.monotonic() - t0, 2)
        console.print(f"[bold red]OpenMinion/Provider failure ({dt}s):[/bold red] {type(exc).__name__}: {exc}")
        log_run(
            {
                "mode": run_mode,
                "token": args.token,
                "session_id": args.session,
                "status": type(exc).__name__,
                "error": str(exc)[:240],
                "latency_s": dt,
                "tool_calls": get_run_state().get("tool_calls"),
                "approvals": decisions,
            }
        )
        return 1

    dt = round(time.monotonic() - t0, 2)
    state = get_run_state()

    console.print(Panel(res.text or "(empty response)", title=f"SolGuard Agent Result ({dt}s)", border_style="green"))
    if state.get("html_path"):
        console.print(f"[bold green]HTML Report:[/bold green] {state['html_path']}")
    if state.get("swap_url"):
        console.print(f"[bold yellow]Approved Swap URL:[/bold yellow] {state['swap_url']}")

    log_run(
        {
            "mode": run_mode,
            "token": args.token,
            "session_id": res.session_id,
            "run_state": res.run_state,
            "status": "ok",
            "latency_s": dt,
            "tool_calls": state.get("tool_calls"),
            "approvals": decisions,
            "verification": state.get("verification"),
            "html_path": state.get("html_path"),
            "stats": res.stats,
        }
    )
    if args.open and state.get("html_path"):
        webbrowser.open(Path(state["html_path"]).as_uri())
    return 0


def cmd_diagnostics(args: argparse.Namespace) -> int:
    runs = load_runs(limit=args.limit)
    if not runs:
        console.print("No diagnostics logged yet. Run `python main.py audit JUP --dry-run` first.")
        return 0
    table = Table(title="SolGuard Minion — OpenMinion & Cortensor Diagnostics")
    table.add_column("UTC Time")
    table.add_column("Mode")
    table.add_column("Token")
    table.add_column("Status")
    table.add_column("Latency")
    table.add_column("Tools")
    table.add_column("Approvals")
    table.add_column("Verifier")
    for r in runs:
        ver = r.get("verification") or {}
        if ver and "checked_numbers" in ver:
            v_flag = "PASS" if ver.get("passed") else "WARN"
            v_str = f"{ver.get('verified_numbers', 0)}/{ver.get('checked_numbers', 0)} ({v_flag})"
        else:
            v_str = "-"
        tools_str = str(len(r.get("tool_calls") or []))
        apprs = r.get("approvals") or []
        appr_str = ",".join(f"{a['tool']}:{a['decision']}" for a in apprs) if apprs else "-"
        table.add_row(
            str(r.get("ts_utc", "")),
            str(r.get("mode", "")),
            str(r.get("token", "")),
            str(r.get("status", "")),
            f"{r.get('latency_s', '?')}s",
            tools_str,
            appr_str,
            v_str,
        )
    console.print(table)
    return 0


def main() -> int:
    parser = argparse.ArgumentParser(description="SolGuard Minion (OpenMinion 0.1 Python SDK)")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_audit = sub.add_parser("audit", help="Run a grounded Solana token audit via OpenMinion")
    p_audit.add_argument("token", help="Solana ticker (e.g. SOL, JUP, BONK) or SPL mint address")
    p_audit.add_argument("--dry-run", action="store_true", help="Run fully offline on fixture (0 API keys)")
    p_audit.add_argument("--fixture-data", action="store_true", help="Use bundled fixture data for Solana token audit")
    p_audit.add_argument("--openrouter", action="store_true", help="Run live OpenMinion Agent via OpenRouter ($OPENROUTER_API_KEY)")
    p_audit.add_argument("--model", default="openai/gpt-4.1-mini", help="Model ID when using --openrouter (e.g. openai/gpt-4.1-mini, google/gemini-2.5-flash)")
    p_audit.add_argument("--local-sim", action="store_true", help="Run real OpenMinion Agent against a local OpenAI-compatible simulator (0 API keys)")
    p_audit.add_argument("--swap-link", action="store_true", help="Also request Jupiter swap link (triggers approval gate)")
    p_audit.add_argument("--approval", choices=("ask", "allow", "deny", "pause"), default="ask")
    p_audit.add_argument("--session", default="solguard-main", help="OpenMinion session_id")
    p_audit.add_argument("--config", default=".openminion/agents.json", help="OpenMinion agents.json path")
    p_audit.add_argument("--timeout", type=float, default=240.0, help="Turn timeout in seconds")
    p_audit.add_argument("--strict-sdk", action="store_true", help="Disable Portal small-model compat shim to reproduce stock OpenMinion 0.1.27 behavior")
    p_audit.add_argument("--open", action="store_true", help="Open generated HTML report in browser")
    p_audit.set_defaults(func=cmd_audit)

    p_diag = sub.add_parser("diagnostics", help="Show logged OpenMinion + Cortensor Portal diagnostics")
    p_diag.add_argument("--limit", type=int, default=15)
    p_diag.set_defaults(func=cmd_diagnostics)

    args = parser.parse_args()
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())


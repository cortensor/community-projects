"""RegimeDesk command-line interface.

  python -m regimedesk run [--provider scripted|cortensor-portal|...]
  python -m regimedesk history
  python -m regimedesk check

Default provider is the offline scripted endpoint ($0, reproducible).
Live providers read credentials from the environment
(CORTENSOR_API_KEY, OPENROUTER_API_KEY, ZAI_API_KEY, ...).
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from openminion import ProviderError, TurnTimeoutError

from . import agent as agent_module
from . import cmc, store
from .scripted_model import MODEL_NAME

LIVE_PROVIDER_MODELS = {
    "cortensor-portal": "oss-20b",
    "cortensor-router": "gpt-oss-20b",
    "openrouter": "nvidia/nemotron-3-ultra-550b-a55b:free",
    "zai": "glm-4.7-flash",
    "ollama": "llama3.1",
    "openai": "gpt-4.1-mini",
}


def _cmd_run(args: argparse.Namespace) -> int:
    project_dir = Path.cwd()
    store_dir = Path(args.store_dir)
    provider = args.provider
    model = args.model or (
        MODEL_NAME if provider == "scripted" else LIVE_PROVIDER_MODELS.get(provider, "")
    )
    if provider != "scripted" and not model:
        print(f"No default model for provider '{provider}'; pass --model.", file=sys.stderr)
        return 2

    def progress(line: str) -> None:
        if args.verbose:
            print(line)

    try:
        report = agent_module.run_briefing(
            project_dir=project_dir,
            store_dir=store_dir,
            provider=provider,
            model=model,
            session_id=args.session,
            approval_mode=args.auto_approve,
            timeout_seconds=args.timeout,
            progress=progress,
        )
    except ProviderError as exc:
        print(f"Provider failed: {exc.code}: {exc.message}", file=sys.stderr)
        if getattr(exc, "details", None):
            print(f"Details: {exc.details}", file=sys.stderr)
        return 2
    except TurnTimeoutError as exc:
        print(f"Turn timed out: {exc}", file=sys.stderr)
        return 3
    except cmc.CMCError as exc:
        print(f"Market data unavailable: {exc}", file=sys.stderr)
        return 4

    print(report.markdown)
    print("--- run diagnostics ---")
    print(f"session: {report.session_id}")
    print(f"provider: {report.provider_label}")
    print(f"stream events: {report.events_seen}")
    print(f"approvals: {json.dumps(report.approvals)}")
    print(f"stats: {json.dumps(report.stats)}")
    if report.skeptic_error:
        print(f"skeptic_error: {report.skeptic_error}")
    if report.approval_denied:
        print("approval denied: save_briefing was not run; nothing persisted")
    if report.fallback_used:
        print("fallback render used (deterministic render from tool evidence)")
    if report.saved_path:
        print(f"saved to: {report.saved_path}")

    if args.out:
        out_path = Path(args.out)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(report.markdown, encoding="utf-8")
        print(f"markdown written: {out_path}")
    return 0


def _cmd_history(args: argparse.Namespace) -> int:
    records = store.read_briefings(limit=args.limit, store_dir=Path(args.store_dir))
    if not records:
        print("No briefings stored yet. Run: python -m regimedesk run")
        return 0
    for record in records:
        print(
            f"{record.get('saved_at')}  {record.get('regime')} "
            f"({record.get('confidence')})  {record.get('headline')}"
        )
    return 0


def _cmd_check(args: argparse.Namespace) -> int:
    import openminion

    print(f"openminion version: {getattr(openminion, 'OPENMINION_VERSION', 'unknown')}")
    try:
        metrics = cmc.fetch_global_metrics()
        print(
            "CoinMarketCap keyless API: reachable "
            f"(BTC dominance {metrics.btc_dominance:.2f}%, "
            f"mcap ${metrics.total_market_cap_usd / 1e12:.3f}T)"
        )
    except cmc.CMCError as exc:
        print(f"CoinMarketCap keyless API: FAILED ({exc})")
        return 4
    config_path = Path.cwd() / ".openminion" / "agents.json"
    print(f"project config: {config_path} ({'present' if config_path.exists() else 'will be created on first run'})")
    print("scripted offline model: available (default provider)")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="regimedesk", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    run_parser = sub.add_parser("run", help="Produce today's regime briefing")
    run_parser.add_argument(
        "--provider",
        default="scripted",
        help="scripted (offline, default) or an OpenMinion preset: "
        + ", ".join(sorted(LIVE_PROVIDER_MODELS)),
    )
    run_parser.add_argument("--model", default=None, help="Model override")
    run_parser.add_argument(
        "--auto-approve",
        choices=["yes", "no", "ask"],
        default="ask",
        help="Approval policy for the save_briefing write (default: ask)",
    )
    run_parser.add_argument("--session", default="regimedesk-daily")
    run_parser.add_argument("--store-dir", default="briefings")
    run_parser.add_argument("--timeout", type=float, default=240.0)
    run_parser.add_argument("--out", default=None, help="Write markdown briefing here")
    run_parser.add_argument("--verbose", action="store_true", help="Print stream events")
    run_parser.set_defaults(func=_cmd_run)

    history_parser = sub.add_parser("history", help="List stored briefings")
    history_parser.add_argument("--limit", type=int, default=10)
    history_parser.add_argument("--store-dir", default="briefings")
    history_parser.set_defaults(func=_cmd_history)

    check_parser = sub.add_parser("check", help="Environment diagnostics")
    check_parser.set_defaults(func=_cmd_check)

    args = parser.parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())

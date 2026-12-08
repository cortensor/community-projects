"""CLI entrypoint for SpecDrift (OpenMinion 0.1.25 API-Contract & Doc Drift Auditor)."""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from rich.console import Console
from rich.table import Table

from .analyzer import compute_drift
from .agent_runner import run_specdrift_audit

console = Console()


def _resolve_api_key(explicit: str | None) -> str:
    if explicit:
        return explicit.strip()
    env_key = os.environ.get("OPENAI_API_KEY", "").strip()
    if env_key:
        return env_key
    for candidate in (Path.home() / ".hermes" / ".env", Path.home() / ".env"):
        if candidate.exists():
            for line in candidate.read_text(encoding="utf-8", errors="ignore").splitlines():
                if line.strip().startswith("OPENAI_API_KEY="):
                    val = line.split("=", 1)[1].strip().strip('"').strip("'")
                    if val and not val.startswith("sk-local"):
                        return val
    return ""


def _render_table(snapshot: dict) -> None:
    table = Table(
        title=f"SpecDrift Contract Audit — {snapshot['repo_name']} v{snapshot['package_version']} "
        f"({snapshot['verdict']} | score={snapshot['drift_score']}/100)"
    )
    table.add_column("Kind", style="cyan")
    table.add_column("Severity", style="bold")
    table.add_column("Symbol / Flag")
    table.add_column("Doc Location")
    table.add_column("Evidence")
    for f in snapshot.get("findings") or []:
        sev = f["severity"]
        sev_styled = f"[red]{sev}[/red]" if sev in ("CRITICAL", "HIGH") else f"[yellow]{sev}[/yellow]"
        table.add_row(f["kind"], sev_styled, f["symbol_or_flag"], f["doc_location"], f["evidence"][:90])
    console.print(table)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="specdrift",
        description="Autonomous API-Contract & Documentation Drift Auditor built on OpenMinion 0.1.25.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_scan = sub.add_parser("scan", help="Run deterministic AST-vs-Markdown contract drift scan (no LLM required).")
    p_scan.add_argument("repo", type=Path, help="Path to target Python repository.")
    p_scan.add_argument("--json", action="store_true", dest="as_json", help="Emit JSON output.")

    p_audit = sub.add_parser("audit", help="Run full live OpenMinion 0.1.25 multi-agent drift audit.")
    p_audit.add_argument("repo", type=Path, help="Path to target Python repository.")
    p_audit.add_argument("--base-url", default=os.environ.get("SPECDRIFT_BASE_URL", "http://127.0.0.1:20128/v1"))
    p_audit.add_argument("--api-key", default=None, help="OpenAI-compatible API key (defaults to OPENAI_API_KEY).")
    p_audit.add_argument("--model", default=os.environ.get("SPECDRIFT_MODEL", "gemini/gemini-3.5-flash-lite"))
    p_audit.add_argument("--session-id", default="specdrift-session-01")
    p_audit.add_argument("--baseline", type=Path, default=None, help="Path to OpenMinion MemoryBundle JSON baseline.")
    p_audit.add_argument("--audit-log", type=Path, default=None, help="Append JSONL run trace to this path.")
    p_audit.add_argument("--apply-patches", action="store_true", help="Approve WRITE_SAFE doc patches via ActionPolicy.")
    p_audit.add_argument("--no-subagent", action="store_true", help="Disable bounded subagent verification.")
    p_audit.add_argument("--json", action="store_true", dest="as_json", help="Emit full JSON bundle.")

    p_bench = sub.add_parser("bench", help="Benchmark multiple models (e.g. Gemma 4 vs Gemini 4) through OpenMinion 0.1.25.")
    p_bench.add_argument("repo", type=Path, help="Path to target Python repository.")
    p_bench.add_argument("--base-url", default=os.environ.get("SPECDRIFT_BASE_URL", "http://127.0.0.1:20128/v1"))
    p_bench.add_argument("--api-key", default=None)
    p_bench.add_argument("--models", required=True, help="Comma-separated model IDs to compare.")
    p_bench.add_argument("--out", type=Path, default=Path("bench_results.json"))

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "scan":
        snap = compute_drift(args.repo)
        if args.as_json:
            print(json.dumps(snap, indent=2))
        else:
            _render_table(snap)
        return 0 if snap["verdict"] == "CLEAN" else 2

    if args.command == "audit":
        api_key = _resolve_api_key(args.api_key)
        if not api_key:
            print("ERROR: Missing API key. Set OPENAI_API_KEY or pass --api-key.", file=sys.stderr)
            return 1
        res = run_specdrift_audit(
            args.repo,
            base_url=args.base_url,
            api_key=api_key,
            model=args.model,
            session_id=args.session_id,
            baseline_path=args.baseline,
            apply_patches=args.apply_patches,
            enable_subagent=not args.no_subagent,
            audit_log_path=args.audit_log,
        )
        if args.as_json:
            print(json.dumps(res, indent=2))
        else:
            _render_table(res["deterministic_truth"])
            console.print(
                f"[green]Model:[/green] {res['model']} | "
                f"[green]Structured JSON:[/green] {res['structured_output_valid']} | "
                f"[green]Stream events:[/green] {res['stream_event_count']} | "
                f"[green]Total:[/green] {res['timing_ms']['total']}ms"
            )
            if res.get("subagent_verification"):
                console.print(f"[cyan]Subagent Verifier:[/cyan] {res['subagent_verification']}")
            if res.get("baseline_diff"):
                console.print(f"[magenta]MemoryBundle Regression Diff:[/magenta] {res['baseline_diff']}")
        return 0

    if args.command == "bench":
        api_key = _resolve_api_key(args.api_key)
        if not api_key:
            print("ERROR: Missing API key. Set OPENAI_API_KEY or pass --api-key.", file=sys.stderr)
            return 1
        models = [m.strip() for m in args.models.split(",") if m.strip()]
        rows = []
        for idx, m in enumerate(models, 1):
            console.print(f"[bold cyan]Benchmarking {idx}/{len(models)}:[/bold cyan] {m}")
            try:
                res = run_specdrift_audit(
                    args.repo,
                    base_url=args.base_url,
                    api_key=api_key,
                    model=m,
                    session_id=f"bench-{idx}-{m.replace('/', '-')}",
                    enable_subagent=True,
                )
                rows.append({"model": m, "ok": True, **res})
            except Exception as exc:
                rows.append({"model": m, "ok": False, "error": f"{type(exc).__name__}: {exc}"})
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(rows, indent=2), encoding="utf-8")
        console.print(f"[bold green]Saved benchmark results -> {args.out}[/bold green]")
        return 0

    return 1


if __name__ == "__main__":
    raise SystemExit(main())

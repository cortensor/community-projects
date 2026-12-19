"""``minionprobe`` command line."""

from __future__ import annotations

import argparse
import logging
import os
import sys

from .harness import ERROR, FAIL, INCONCLUSIVE, PASS, REGISTRY, Settings, environment, run_probes
from .report import write_reports
from .upstream import upstream_for

COLORS = {PASS: "\033[32m", FAIL: "\033[31m", ERROR: "\033[35m", INCONCLUSIVE: "\033[33m"}
RESET = "\033[0m"


def _color(status: str) -> str:
    if not sys.stdout.isatty() or os.environ.get("NO_COLOR"):
        return status
    return f"{COLORS[status]}{status}{RESET}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="minionprobe",
                                     description="Probe OpenMinion's building blocks and draft bug reports.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    run_p = sub.add_parser("run", help="run probes")
    run_p.add_argument("--mode", choices=["mock", "live"], default="mock",
                       help="mock: scripted local model (deterministic, free). live: a real provider.")
    run_p.add_argument("--provider", default="groq",
                       help="live mode provider id, e.g. groq, openai, openrouter, ollama, cortensor-portal")
    run_p.add_argument("--model", default=None, help="override the provider's model")
    run_p.add_argument("--only", nargs="*", default=None, help="probe ids or building blocks, e.g. PERM-02 sessions")
    run_p.add_argument("--out", default="probe-results", help="output directory")
    run_p.add_argument("--timeout", type=float, default=90.0, help="per-turn timeout in seconds")

    tri_p = sub.add_parser("triage", help="let an OpenMinion agent triage a report and draft issues")
    tri_p.add_argument("--report", default="probe-results/report.json", help="report.json from `minionprobe run`")
    tri_p.add_argument("--out", default="probe-results/triage", help="where approved issue drafts are saved")
    tri_p.add_argument("--mode", choices=["mock", "live"], default="live",
                       help="live: a real model (default). mock: scripted model, no API key.")
    tri_p.add_argument("--provider", default="groq", help="live provider id, e.g. groq, openai, cortensor-portal")
    tri_p.add_argument("--model", default=None, help="override the provider's model")
    tri_p.add_argument("--timeout", type=float, default=300.0, help="turn timeout in seconds")
    tri_p.add_argument("--yes", action="store_true", help="approve every write without asking")
    tri_p.add_argument("--no-relay", action="store_true",
                       help="talk to the provider directly, without removing invalid task_update fields "
                            "(shows openminion#719 as it is)")

    sub.add_parser("list", help="list probes")
    args = parser.parse_args(argv)

    logging.disable(logging.WARNING)
    from . import probes  # noqa: F401

    if args.cmd == "list":
        for p in REGISTRY:
            print(f"{p.probe_id:9} {p.block:12} {p.title}")
        return 0

    if args.cmd == "triage":
        return _triage(args)

    settings = Settings(mode=args.mode, provider=args.provider, model=args.model, timeout_s=args.timeout)
    env = environment()
    print(f"MinionProbe · OpenMinion {env['openminion']} · mode={settings.mode}"
          + (f" provider={settings.provider}" if settings.mode == "live" else ""))
    print("-" * 72)

    def show(r):
        print(f"{_color(r.status):>22}  {r.probe_id:9} {r.title}")
        if r.status in (FAIL, ERROR):
            print(f"{'':13}↳ {r.actual}")
            refs = upstream_for(r.probe_id)
            if refs:
                print(f"{'':13}↳ already tracked upstream: {', '.join(refs)}")

    results = run_probes(settings, args.only, on_result=show)
    paths = write_reports(results, settings, args.out)
    counts = {s: sum(1 for r in results if r.status == s) for s in (PASS, FAIL, ERROR, INCONCLUSIVE)}
    print("-" * 72)
    print(f"{counts[PASS]} passed, {counts[FAIL]} failed, {counts[ERROR]} errored, {counts[INCONCLUSIVE]} inconclusive")
    print(f"Report: {paths['markdown']}\nIssue drafts: {paths['issues']}/")
    return 1 if counts[FAIL] or counts[ERROR] else 0


def _triage(args: argparse.Namespace) -> int:
    from pathlib import Path

    from .triage import run_triage

    if not Path(args.report).exists():
        print(f"No report at {args.report}. Run `minionprobe run` first.")
        return 2
    settings = Settings(mode=args.mode, provider=args.provider, model=args.model, timeout_s=args.timeout)
    print(f"MinionProbe triage agent · OpenMinion {environment()['openminion']} · mode={settings.mode}"
          + (f" provider={settings.provider}" if settings.mode == "live" else ""))
    print(f"Reading {args.report}")
    print("-" * 72)
    try:
        text, saved, result = run_triage(args.report, args.out, settings, auto_yes=args.yes,
                                         relay=False if args.no_relay else None)
    except Exception as exc:  # noqa: BLE001
        if type(exc).__name__ != "ProviderError":
            raise
        print(f"The model provider failed: {exc}")
        if "RATE_LIMITED" in str(exc) or "rate limit" in str(exc).lower():
            print("This is the provider's per-minute quota, not an OpenMinion problem. Wait about a minute and "
                  "run again, or use a model with its own quota, e.g. --model openai/gpt-oss-20b.")
        else:
            print("Try another --model (Groq: openai/gpt-oss-120b, openai/gpt-oss-20b) or another --provider.")
        return 3
    print("-" * 72)
    print(text.strip())
    print("-" * 72)
    stats = result.stats or {}
    print(f"run_id={result.run_id} · llm_calls={stats.get('llm_calls')} · tool_calls={stats.get('tool_calls')}")
    removed = (result.metadata or {}).get("minionprobe_relay_removed_task_update")
    if removed is not None:
        print(f"relay: removed {removed} optional task_update field(s) from model replies (openminion#719 workaround)")
    print(f"Saved {len(saved)} issue draft(s)" + (f" to {args.out}/" if saved else ""))
    for p in saved:
        print(f"  - {p.name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

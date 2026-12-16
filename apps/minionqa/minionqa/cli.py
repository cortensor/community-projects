"""MinionQA command line: one command runs a suite and writes reports.

    python -m minionqa run cases/example.yaml --providers echo,ollama \
        --model qwen2.5:1.5b --out evidence/run-1

Exit code 0 when every case passes on every provider, 1 otherwise,
2 on usage/case-file errors — CI friendly.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .cases import CaseFileError, load_suite
from .report import render_terminal, write_reports
from .runner import run_suite

KNOWN_PROVIDERS = {"echo", "ollama", "fake"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="minionqa", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    run = sub.add_parser("run", help="run a YAML case suite")
    run.add_argument("cases", help="path to YAML case file")
    run.add_argument(
        "--providers", default="echo",
        help="comma-separated: echo, ollama, fake (default: echo)",
    )
    run.add_argument("--model", default=None,
                     help="Ollama model name (default: config value)")
    run.add_argument("--only", default=None,
                     help="comma-separated case ids to run")
    run.add_argument("--out", default="minionqa-report",
                     help="report output directory")
    run.add_argument("--workdir", default=".minionqa-runs",
                     help="isolated OpenMinion config/state directory")
    args = parser.parse_args(argv)

    providers = [p.strip() for p in args.providers.split(",") if p.strip()]
    unknown = set(providers) - KNOWN_PROVIDERS
    if unknown:
        print(f"unknown provider(s): {sorted(unknown)}", file=sys.stderr)
        return 2
    try:
        suite = load_suite(args.cases)
    except CaseFileError as exc:
        print(str(exc), file=sys.stderr)
        return 2
    only = (
        {s.strip() for s in args.only.split(",") if s.strip()}
        if args.only else None
    )
    if only:
        missing = only - {c.id for c in suite.cases}
        if missing:
            print(f"unknown case id(s): {sorted(missing)}", file=sys.stderr)
            return 2

    results = run_suite(
        suite, providers, Path(args.workdir), model=args.model, only=only
    )
    print(render_terminal(suite, results))
    md_path, json_path = write_reports(suite, results, Path(args.out))
    print(f"\nReports written: {md_path} , {json_path}")
    return 0 if all(r.passed for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())

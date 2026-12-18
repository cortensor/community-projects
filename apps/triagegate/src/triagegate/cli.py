"""TriageGate command line."""

import argparse
import math
from pathlib import Path
import sys
from uuid import uuid4

from . import verify


def _positive_timeout(value: str) -> float:
    try:
        timeout = float(value)
    except ValueError as exc:
        raise argparse.ArgumentTypeError("timeout must be a positive number") from exc
    if not math.isfinite(timeout) or timeout <= 0:
        raise argparse.ArgumentTypeError("timeout must be a positive number")
    return timeout


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    if argv and argv[0] == "verify":
        return verify.main(argv[1:])

    parser = argparse.ArgumentParser(description="Run or verify TriageGate issue triage.")
    commands = parser.add_subparsers(dest="command", required=True)
    run_parser = commands.add_parser("run", help="classify issues and gate proposed writes")
    commands.add_parser("verify", help="verify the artifacts in an output directory")
    for name in ("issues", "policy", "patterns", "out"):
        run_parser.add_argument(f"--{name}", required=True, type=Path)
    run_parser.add_argument("--session", help="shared OpenMinion session ID")
    run_parser.add_argument("--approve-close", action="store_true")
    run_parser.add_argument("--followup")
    run_parser.add_argument("--from", dest="previous_path", type=Path)
    run_parser.add_argument("--agent", dest="agent_id")
    run_parser.add_argument("--timeout", type=_positive_timeout, help="per-turn timeout in seconds")
    args = parser.parse_args(argv)

    from .runner import load_previous_report, run

    options = vars(args)
    options.pop("command")
    previous_path = options.pop("previous_path")
    try:
        previous = load_previous_report(previous_path) if previous_path is not None else None
        if (previous is None) != (args.followup is None):
            raise ValueError("--followup and --from must be supplied together")
        options["session"] = (args.session or "").strip() or uuid4().hex
        run(**options, previous=previous)
    except (OSError, ValueError) as exc:
        print(f"triagegate: {exc}", file=sys.stderr)
        return 1
    return 0

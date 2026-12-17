"""VetMinion CLI.

Exit codes: 0 verdict produced (and written if approved), 2 approval denied
or write did not happen, 3 ProviderError, 4 TurnTimeoutError,
5 structured-output validation failed after retry, 1 other errors.
"""

from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
from pathlib import Path

from .agent import vet_listing
from .ledger import read_entries


def _default_home() -> Path:
    return Path(os.environ.get("VETMINION_HOME", ".vetminion-home"))


def _cmd_vet(args: argparse.Namespace) -> int:
    from openminion import AgentOutputValidationError, ProviderError, TurnTimeoutError

    home = Path(args.home)
    out_dir = Path(args.out)
    ledger_path = home / "vetting-ledger.jsonl"
    provider = args.provider or os.environ.get("OPENMINION_PROVIDER", "zai")
    model = args.model or os.environ.get("OPENMINION_MODEL")
    if provider == "zai" and not model:
        model = "glm-4.7-flash"  # free tier; preset default is a paid model
    if provider == "echo":
        from .offline import install_offline_completer

        install_offline_completer(args.source)
        print("[vetminion] offline echo completer installed (no model call)")
    print(f"[vetminion] provider={provider} model={model or '-'} source={args.source}")
    try:
        verdict = vet_listing(
            args.source,
            home=home,
            out_dir=out_dir,
            ledger_path=ledger_path,
            provider=provider,
            model=model,
            approval=args.approval,
            session_id=args.session_id,
            timeout_seconds=args.timeout,
        )
    except ProviderError as exc:
        print(f"[vetminion] provider failed: {exc}", file=sys.stderr)
        return 3
    except TurnTimeoutError as exc:
        print(f"[vetminion] turn timed out: {exc}", file=sys.stderr)
        return 4
    except AgentOutputValidationError as exc:
        print(f"[vetminion] structured output invalid after retry: {exc}", file=sys.stderr)
        return 5
    print(json.dumps(verdict.model_dump(), indent=2, ensure_ascii=False))
    brief = out_dir / "VETTING_BRIEF.md"
    if brief.exists():
        print(f"[vetminion] brief written: {brief}")
        return 0
    print("[vetminion] verdict produced but brief not written (approval denied?)")
    return 2


def _cmd_doctor(args: argparse.Namespace) -> int:
    home = Path(args.home)
    env = dict(os.environ)
    env["OPENMINION_HOME"] = str(home)
    env["OPENMINION_DATA_ROOT"] = str(home / ".openminion")
    for cmd in (
        [sys.executable, "-m", "openminion", "status", "readiness"],
        [sys.executable, "-m", "openminion", "doctor", "--check-turn", "--json"],
    ):
        print(f"$ {' '.join(cmd[2:])}")
        proc = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=180)
        print(proc.stdout[-3000:])
        if proc.stderr.strip():
            print(proc.stderr[-1000:], file=sys.stderr)
    return 0


def _cmd_history(args: argparse.Namespace) -> int:
    entries = read_entries(Path(args.home) / "vetting-ledger.jsonl")
    if not entries:
        print("(ledger empty)")
        return 0
    for e in entries:
        print(
            f"{e.get('ts','')}  {e.get('verdict','?'):>11}  score={e.get('score')}  "
            f"{e.get('listing_title','')}"
        )
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="vetminion", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    p_vet = sub.add_parser("vet", help="Vet one listing (URL or file path)")
    p_vet.add_argument("source")
    p_vet.add_argument("--home", default=str(_default_home()))
    p_vet.add_argument("--out", default="dist/vetting")
    p_vet.add_argument("--provider", default=None, help="zai (default), echo, ollama, cortensor-portal, ...")
    p_vet.add_argument("--model", default=None)
    p_vet.add_argument("--approval", choices=["ask", "yes", "no"], default="ask")
    p_vet.add_argument("--session-id", default=None)
    p_vet.add_argument("--timeout", type=float, default=None)
    p_vet.set_defaults(func=_cmd_vet)

    p_doc = sub.add_parser("doctor", help="OpenMinion readiness + turn diagnostics")
    p_doc.add_argument("--home", default=str(_default_home()))
    p_doc.set_defaults(func=_cmd_doctor)

    p_hist = sub.add_parser("history", help="Show the vetting ledger")
    p_hist.add_argument("--home", default=str(_default_home()))
    p_hist.set_defaults(func=_cmd_history)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    raise SystemExit(main())

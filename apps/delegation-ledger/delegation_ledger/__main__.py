"""Command line: serve, run, list, verify, routes."""
from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from .agent_runner import RunFailure, run_task
from .ledger import Ledger
from .providers import ROUTES, route_status
from .server import SAMPLE_TASK, serve

DEFAULT_WORKDIR = os.environ.get("LEDGER_HOME", ".delegation-ledger")


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="delegation-ledger")
    parser.add_argument("--workdir", default=DEFAULT_WORKDIR)
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="run the web desk")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8765)

    p_run = sub.add_parser("run", help="delegate one task and file the receipt")
    p_run.add_argument("task", nargs="?", default=SAMPLE_TASK)
    p_run.add_argument("--route", default="ollama", choices=sorted(ROUTES))
    p_run.add_argument("--typed-output", action="store_true")
    p_run.add_argument("--subagent-review", action="store_true")
    p_run.add_argument("--decision", default="approved",
                       choices=["approved", "rejected", "ask"])
    p_run.add_argument("--timeout", type=float, default=600)

    sub.add_parser("list", help="list filed receipts")
    sub.add_parser("verify", help="verify the hash chain")
    sub.add_parser("routes", help="show provider routes and key state")

    args = parser.parse_args(argv)
    workdir = Path(args.workdir)

    if args.command == "serve":
        serve(workdir, args.host, args.port)
        return 0
    if args.command == "routes":
        for route in ROUTES.values():
            s = route_status(route)
            key = "no key needed" if not s["needs_key"] else (
                f"{s['api_key_env']} set" if s["key_present"]
                else f"{s['api_key_env']} NOT set")
            print(f"{s['id']:18} {s['model']:24} {key}")
        return 0

    ledger = Ledger(workdir / "ledger.db")
    if args.command == "list":
        for r in ledger.list():
            print(f"{r['id']}  {r['decision']:8}  {r['brief'].get('verdict','?'):10} "
                  f"{r['task'][:80]}")
        print(f"{ledger.count()} receipt(s)")
        return 0
    if args.command == "verify":
        result = ledger.verify_chain()
        print(json.dumps(result, indent=2))
        return 0 if result["ok"] else 1
    if args.command == "run":
        try:
            draft = run_task(
                args.task, args.route, ledger, workdir,
                typed_output=args.typed_output,
                subagent_review=args.subagent_review,
                timeout_seconds=args.timeout,
                on_event=lambda e: print(f"[{e['t']:6.1f}s] {e['kind']}: {e['detail']}"))
        except RunFailure as exc:
            print(f"Run failed ({exc.kind}): {exc.message}", file=sys.stderr)
            return 2
        brief = draft["brief"]
        print(f"\nVerdict: {brief['verdict']}  Priority: {brief['priority']}")
        print(brief["summary"])
        for step in brief["next_steps"]:
            print(f"- {step}")
        decision = args.decision
        if decision == "ask":
            decision = "approved" if input("File as approved? [y/N] ").lower() == "y" \
                else "rejected"
        receipt = ledger.file_receipt(
            task=draft["task"], route=draft["route"], model=draft["model"],
            session_id=draft["session_id"], run_id=draft["run_id"],
            brief=brief, tool_log=draft["tool_log"], signals=draft["signals"],
            stats={**draft["stats"], "seconds": draft["seconds"],
                   "approvals": draft["approvals"]},
            decision=decision)
        print(f"\nFiled receipt {receipt['id']} ({decision})")
        print(f"Proof hash: {receipt['proof_hash']}")
        print(f"Chain: {ledger.verify_chain()}")
        return 0
    return 1


if __name__ == "__main__":
    raise SystemExit(main())

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from datetime import UTC, datetime
from pathlib import Path

from .agent import run_triage, write_offline_config
from .bridge import BridgeConfig, serve_bridge
from .demo import DemoOptions, run_demo
from .diagnostics import DiagnosticsReport
from .probes import run_probes
from .receipt import (
    build_receipt,
    default_receipt_path,
    load_receipt,
    receipt_to_markdown,
    relink_receipt,
    write_receipt,
)
from .store import IssueStore

DEFAULT_FIXTURES = Path(__file__).resolve().parents[2] / "fixtures" / "issues.json"
DEFAULT_OFFLINE_CONFIG = Path(__file__).resolve().parents[2] / ".openminion" / "agents.json"
DEFAULT_REPORTS = Path(__file__).resolve().parents[2] / "reports"


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="openminion-triage",
        description="A reproducible OpenMinion triage lab with a diagnostics report.",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    listing = subparsers.add_parser("list-issues", help="List the issues in the corpus.")
    listing.add_argument("--fixtures", default=str(DEFAULT_FIXTURES))

    run = subparsers.add_parser("run", help="Triage one issue with the OpenMinion SDK.")
    run.add_argument("--issue", required=True)
    run.add_argument("--fixtures", default=str(DEFAULT_FIXTURES))
    run.add_argument("--config", default=None, help="OpenMinion config file for the run.")
    run.add_argument(
        "--live",
        action="store_true",
        help="Use a real provider instead of the offline echo provider.",
    )
    run.add_argument("--session-id", default=None)
    run.add_argument("--model", default=None)
    run.add_argument(
        "--plain",
        action="store_true",
        help="Skip structured output validation on a live run.",
    )
    run.add_argument(
        "--structured",
        action="store_true",
        help="Validate against TriageDecision on an offline run; the echo provider fails it.",
    )
    run.add_argument("--force-tools", action="store_true")
    run.add_argument("--timeout", type=float, default=None)
    run.add_argument("--json", action="store_true")
    run.add_argument("--reports", default=str(DEFAULT_REPORTS))
    run.add_argument("--receipt-out", default=None, help="Write the run receipt to this path.")
    run.add_argument("--no-receipt", action="store_true", help="Do not write a run receipt.")

    probe = subparsers.add_parser(
        "probe",
        help="Exercise the SDK building blocks and write a diagnostics report.",
    )
    probe.add_argument("--fixtures", default=str(DEFAULT_FIXTURES))
    probe.add_argument("--config", default=None)
    probe.add_argument("--live", action="store_true", help="Probe against a real provider.")
    probe.add_argument("--out", default=None, help="Write the report JSON to this path.")

    report = subparsers.add_parser("report", help="Print a diagnostics report as markdown.")
    report.add_argument("--in", dest="source", required=True)

    receipt = subparsers.add_parser("receipt", help="Print a run receipt as markdown.")
    receipt.add_argument("--in", dest="source", required=True)
    receipt.add_argument(
        "--relink",
        action="store_true",
        help="Recompute the claim links from the recorded tool observations, without "
        "changing the file.",
    )

    init = subparsers.add_parser("init-config", help="Write the offline echo provider config.")
    init.add_argument("--out", default=str(DEFAULT_OFFLINE_CONFIG))

    doctor = subparsers.add_parser("doctor", help="Run the OpenMinion doctor check.")
    doctor.add_argument("--config", default=None)
    doctor.add_argument("--check-turn", action="store_true")

    bridge = subparsers.add_parser(
        "bridge",
        help="Serve a local chat-completions to responses bridge for Responses-only gateways.",
    )
    bridge.add_argument("--host", default="127.0.0.1")
    bridge.add_argument("--port", type=int, default=8765)
    bridge.add_argument("--upstream", default="https://agentrouter.org/v1")
    bridge.add_argument("--timeout", type=float, default=300.0)
    bridge.add_argument(
        "--debug-log",
        default=None,
        help="Append translated requests and upstream responses to this file.",
    )
    bridge.add_argument(
        "--no-repair-task-update",
        action="store_true",
        help="Keep question_quote fields that the OpenMinion task contract rejects.",
    )

    demo = subparsers.add_parser(
        "demo",
        help="Run the whole demo sequence: corpus, one run, the receipt, the report.",
    )
    demo.add_argument("--issue", default="ISS-101")
    demo.add_argument("--fixtures", default=str(DEFAULT_FIXTURES))
    demo.add_argument("--config", default=None, help="OpenMinion config file for a live run.")
    demo.add_argument("--live", action="store_true", help="Use a real provider.")
    demo.add_argument("--model", default=None)
    demo.add_argument("--timeout", type=float, default=None)
    demo.add_argument("--reports", default=str(DEFAULT_REPORTS))
    return parser


def _resolve_config(args: argparse.Namespace) -> tuple[Path, bool]:
    if getattr(args, "live", False):
        candidate = getattr(args, "config", None)
        if candidate is None:
            candidate = os.environ.get("OPENMINION_CONFIG_PATH") or str(
                Path.home() / ".openminion" / "agents.json"
            )
        path = Path(candidate)
        if not path.exists():
            raise SystemExit(
                f"live mode needs an OpenMinion config file; {path} does not exist. "
                "Run `openminion setup --provider <p> --model <m> --no-chat` first."
            )
        return path, True
    candidate = getattr(args, "config", None)
    if candidate is None:
        return DEFAULT_OFFLINE_CONFIG, False
    return Path(candidate), False


def wants_structured_output(*, live: bool, plain: bool, structured: bool) -> bool:
    if plain:
        return False
    return live or structured


def _cmd_run(args: argparse.Namespace, argv: list[str]) -> int:
    store = IssueStore.from_file(args.fixtures)
    config_path, live = _resolve_config(args)
    if not live and not config_path.exists():
        write_offline_config(config_path)
    structured = wants_structured_output(live=live, plain=args.plain, structured=args.structured)
    run = run_triage(
        store,
        config_path,
        args.issue,
        session_id=args.session_id,
        model=args.model,
        structured=structured,
        force_tools=args.force_tools,
        timeout_seconds=args.timeout,
    )
    receipt_payload: dict[str, object] | None = None
    receipt_path: Path | None = None
    if not args.no_receipt:
        moment = datetime.now(UTC)
        issue = store.require(args.issue)
        command = _command_line(argv)
        receipt_payload = build_receipt(
            run,
            issue,
            mode="live" if live else "offline",
            config_path=config_path,
            command=command,
            moment=moment,
        )
        target = (
            Path(args.receipt_out)
            if args.receipt_out
            else default_receipt_path(args.reports, args.issue, moment)
        )
        receipt_path = write_receipt(receipt_payload, target)
    if args.json:
        print(json.dumps(run.to_dict(), indent=2))
    else:
        print(f"issue {run.issue_id}")
        print(f"  mode     {'live' if live else 'offline'}")
        print(f"  provider {run.provider} / {run.model}")
        print(f"  session   {run.session_id}")
        print(f"  run id    {run.run_id}")
        print(f"  state     {run.run_state}")
        print(f"  tools     {run.tools}")
        print(f"  stats     {run.stats}")
        if not structured:
            print(
                "  schema    not checked: the offline echo provider cannot emit a "
                "TriageDecision, run with --live for a validated decision"
                if not live
                else "  schema    not checked (--plain)"
            )
        if run.decision is not None:
            print(run.decision.to_markdown())
            _print_evidence_links(receipt_payload)
        elif run.text:
            print(f"  reply     {run.text}")
        if run.error:
            print(f"  error     [{run.error_kind}] {run.error}")
    if receipt_path is not None:
        print(f"  receipt   {receipt_path}")
    return 0 if run.error is None else 1


def _print_evidence_links(receipt_payload: dict[str, object] | None) -> None:
    if not receipt_payload:
        return
    links = receipt_payload.get("evidence_links")
    if not isinstance(links, list) or not links:
        print("  evidence  no claim could be tied back to a tool call")
        return
    print("  evidence")
    for link in links:
        if not isinstance(link, dict):
            continue
        tool = link.get("tool") or "unlinked"
        claim = str(link.get("claim", ""))
        print(f"    - [{link.get('match')}] {tool}: {claim}")


def _cmd_probe(args: argparse.Namespace) -> int:
    store = IssueStore.from_file(args.fixtures)
    config_path, live = _resolve_config(args)
    if not live and not config_path.exists():
        write_offline_config(config_path)
    report = run_probes(store, config_path, live=live)
    if args.out:
        target = Path(args.out)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(json.dumps(report.to_dict(), indent=2), encoding="utf-8")
        print(f"report written to {target}")
    print(report.to_markdown())
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    payload = json.loads(Path(args.source).read_text(encoding="utf-8"))
    print(DiagnosticsReport.from_dict(payload).to_markdown())
    return 0


def _cmd_receipt(args: argparse.Namespace) -> int:
    payload = load_receipt(args.source)
    if args.relink:
        payload = relink_receipt(payload)
    print(receipt_to_markdown(payload))
    return 0


def _cmd_init_config(args: argparse.Namespace) -> int:
    path = write_offline_config(args.out)
    print(f"offline config written to {path}")
    return 0


def _cmd_doctor(args: argparse.Namespace) -> int:
    command = ["openminion", "--config", str(args.config)] if args.config else ["openminion"]
    command.extend(["doctor", "--json"])
    if args.check_turn:
        command.append("--check-turn")
    completed = subprocess.run(command, check=False, capture_output=True, text=True)
    sys.stdout.write(completed.stdout)
    sys.stderr.write(completed.stderr)
    return completed.returncode


def _cmd_bridge(args: argparse.Namespace) -> int:
    config = BridgeConfig(
        upstream_url=args.upstream,
        timeout_seconds=args.timeout,
        debug_log_path=args.debug_log,
        repair_task_update=not args.no_repair_task_update,
    )
    serve_bridge(config, host=args.host, port=args.port)
    return 0


def _command_line(argv: list[str]) -> str:
    return "openminion-triage " + " ".join(shlex.quote(part) for part in argv)


def _cmd_demo(args: argparse.Namespace, argv: list[str]) -> int:
    options = DemoOptions(
        fixtures=Path(args.fixtures),
        reports=Path(args.reports),
        config=Path(args.config) if args.config else None,
        issue=args.issue,
        model=args.model,
        timeout_seconds=args.timeout,
        live=bool(args.live),
        command=_command_line(argv),
    )
    return run_demo(options)


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    raw_argv = list(sys.argv[1:] if argv is None else argv)
    args = parser.parse_args(raw_argv)
    if args.command == "list-issues":
        store = IssueStore.from_file(args.fixtures)
        for issue in store.list():
            print(issue.summary_line())
        return 0
    if args.command == "run":
        return _cmd_run(args, raw_argv)
    if args.command == "probe":
        return _cmd_probe(args)
    if args.command == "report":
        return _cmd_report(args)
    if args.command == "receipt":
        return _cmd_receipt(args)
    if args.command == "init-config":
        return _cmd_init_config(args)
    if args.command == "doctor":
        return _cmd_doctor(args)
    if args.command == "bridge":
        return _cmd_bridge(args)
    if args.command == "demo":
        return _cmd_demo(args, raw_argv)
    parser.error(f"unknown command {args.command}")
    return 2


if __name__ == "__main__":
    raise SystemExit(main())

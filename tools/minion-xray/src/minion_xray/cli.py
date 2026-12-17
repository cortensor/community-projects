"""Command line entry point for Minion X-Ray."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from pathlib import Path
from typing import cast

from minion_xray.desktop import launch_app
from minion_xray.models import PROVIDER_PRESETS, ProviderPresetId, WSEvent, WSEventType
from minion_xray.proxy import ProxyRouteRegistry
from minion_xray.proxy.cli_wrap import _build_app, _start_server, _stop_server, run_wrapped_command
from minion_xray.runtime.approval_hub import ApprovalHub
from minion_xray.runtime.config_bridge import ManagedConfigBridge, SettingsStore
from minion_xray.runtime.doctor import DoctorWorkflow, DoctorWorkflowError
from minion_xray.storage.db import TraceStore


def build_parser() -> argparse.ArgumentParser:
    """Build the argparse parser with start/demo/wrap/diagnose subcommands."""
    parser = argparse.ArgumentParser(
        prog="minion-xray",
        description="Minion X-Ray: local X-Ray workbench for OpenMinion agent runs.",
    )
    sub = parser.add_subparsers(dest="command")

    start = sub.add_parser("start", help="Launch the local server and desktop window")
    start.add_argument("--port", type=int, default=8787, help="Preferred local port (default 8787)")
    start.add_argument(
        "--web", action="store_true", help="Open the browser UI instead of pywebview"
    )
    start.add_argument("--demo", action="store_true", help="Preload the two offline demo traces")
    start.add_argument(
        "--data-dir", type=Path, default=None, help="Data directory for settings and DB"
    )
    start.add_argument(
        "--workspace", type=Path, default=None, help="OpenMinion workspace directory"
    )
    start.add_argument("--no-browser", action="store_true", help="Do not open a browser window")
    start.set_defaults(func=_cmd_start)

    demo = sub.add_parser("demo", help="Launch with offline demo traces preloaded")
    demo.add_argument("--port", type=int, default=8787, help="Preferred local port (default 8787)")
    demo.add_argument("--web", action="store_true", help="Open the browser UI instead of pywebview")
    demo.add_argument(
        "--data-dir", type=Path, default=None, help="Data directory for settings and DB"
    )
    demo.add_argument("--no-browser", action="store_true", help="Do not open a browser window")
    demo.set_defaults(func=_cmd_demo)

    wrap = sub.add_parser("wrap", help="Run an external CLI through a temporary X-Ray proxy")
    wrap.add_argument("--preset", choices=sorted(PROVIDER_PRESETS), required=True)
    wrap.add_argument("--upstream-base-url", default=None, help="Override the preset upstream URL")
    wrap.add_argument("--db-path", type=Path, default=None, help="TraceStore SQLite database path")
    wrap.add_argument("--title", default=None, help="Title for the recorded trace run")
    wrap.add_argument("command", nargs=argparse.REMAINDER, help="Command to run after '--'")
    wrap.set_defaults(func=_cmd_wrap)

    diagnose = sub.add_parser("diagnose", help="Run the AI Doctor on one stored run")
    diagnose.add_argument("run_id", help="Run id to diagnose")
    diagnose.add_argument(
        "--db-path", type=Path, default=None, help="TraceStore SQLite database path"
    )
    diagnose.add_argument(
        "--data-dir", type=Path, default=None, help="Data directory for runtime config"
    )
    diagnose.add_argument(
        "--export-patch", action="store_true", help="Allow exporting a patch file"
    )
    diagnose.set_defaults(func=_cmd_diagnose)
    return parser


def _cmd_start(args: argparse.Namespace) -> int:
    return launch_app(
        port=args.port,
        web_only=args.web,
        preload_demo=args.demo,
        data_dir=args.data_dir,
        workspace_dir=args.workspace,
        open_browser=not args.no_browser,
    )


def _cmd_demo(args: argparse.Namespace) -> int:
    return launch_app(
        port=args.port,
        web_only=args.web,
        preload_demo=True,
        data_dir=args.data_dir,
        workspace_dir=None,
        open_browser=not args.no_browser,
    )


def _cmd_wrap(args: argparse.Namespace) -> int:
    command = list(args.command)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        print("minion-xray wrap: missing command after '--'", file=sys.stderr)
        return 2
    return run_wrapped_command(
        command,
        preset=cast(ProviderPresetId, args.preset),
        upstream_base_url=args.upstream_base_url,
        db_path=args.db_path,
        title=args.title,
    )


@contextmanager
def _ephemeral_diagnose_proxy(store: TraceStore, settings_store: SettingsStore) -> Iterator[int]:
    """Run a temporary local proxy so standalone ``diagnose`` works without ``start``."""
    registry = ProxyRouteRegistry.from_presets()
    for preset_id, upstream_url in settings_store.get_all_upstreams().items():
        registry.register(preset_id, upstream_url)
    port, sock, server, thread = _start_server(_build_app(store, registry))
    try:
        yield port
    finally:
        _stop_server(server, sock, thread)


def _prompt_cli_approval(hub: ApprovalHub, event: WSEvent) -> None:
    if event.type != WSEventType.WORKBENCH_APPROVAL_REQUESTED:
        return
    approval_id = str(event.payload.get("approval_id") or "")
    if not approval_id:
        return
    if not sys.stdin.isatty():
        hub.resolve(approval_id, "deny")
        return
    tool_name = str(event.payload.get("tool_name") or "unknown")
    risk = str(event.payload.get("risk_summary") or "")
    print(f"\n[Approval Required] {tool_name}: {risk}", file=sys.stderr)
    try:
        answer = input("Approve this action? [y/N]: ").strip().lower()
    except EOFError:
        answer = ""
    hub.resolve(approval_id, "allow_once" if answer in {"y", "yes"} else "deny")


def _cmd_diagnose(args: argparse.Namespace) -> int:
    if args.data_dir is not None:
        data_path = Path(args.data_dir).expanduser().resolve()
    elif args.db_path is not None:
        data_path = Path(args.db_path).expanduser().resolve().parent
    else:
        data_path = Path.cwd() / "data"
    data_path.mkdir(parents=True, exist_ok=True)
    db_file = (
        Path(args.db_path).expanduser().resolve()
        if args.db_path is not None
        else data_path / "minion_xray.db"
    )
    store = TraceStore(db_file)
    settings_store = SettingsStore(data_path)
    hub_ref: list[ApprovalHub] = []
    approval_hub = ApprovalHub(
        emit_event=lambda ev: _prompt_cli_approval(hub_ref[0], ev) if hub_ref else None
    )
    hub_ref.append(approval_hub)
    doctor: DoctorWorkflow | None = None
    try:
        with _ephemeral_diagnose_proxy(store, settings_store) as proxy_port:
            config_bridge = ManagedConfigBridge(data_path, proxy_port)
            doctor = DoctorWorkflow(
                store=store,
                settings_store=settings_store,
                config_bridge=config_bridge,
                approval_hub=approval_hub,
            )
            report = doctor.diagnose_run(args.run_id, export_patch=args.export_patch)
    except DoctorWorkflowError as exc:
        print(f"Diagnosis failed [{exc.error_code}]: {exc.diagnostic_message}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - surface a clear CLI error instead of a traceback
        print(f"Diagnosis failed: {exc}", file=sys.stderr)
        return 1
    finally:
        if doctor is not None:
            doctor.shutdown()
        approval_hub.cancel_all()
        store.close()
    print(json.dumps(report.model_dump(mode="json"), ensure_ascii=False, indent=2))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entry point; returns a process exit code."""
    parser = build_parser()
    try:
        args = parser.parse_args(list(argv) if argv is not None else None)
    except SystemExit as exc:
        code = exc.code if isinstance(exc.code, int) else 0
        return code
    if args.command is None:
        parser.print_help()
        return 0
    handler = args.func
    return int(handler(args))


__all__ = ["build_parser", "main"]

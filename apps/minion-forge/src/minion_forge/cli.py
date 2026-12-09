"""CLI entrypoint for MinionForge."""

from __future__ import annotations

import argparse
from collections.abc import Iterator
from contextlib import contextmanager
import json
import logging
import os
from pathlib import Path
import re
import sys
from typing import Any, Sequence

from minion_forge.config import (
    DEFAULT_AUDIT_REPORT_PATH,
    DEFAULT_RUNS_DIR,
    DEFAULT_SAMPLE_TRACE_PATH,
    redact_paths,
)
from minion_forge.cortensor_probe import (
    CortensorProbeError,
    DEFAULT_CORTENSOR_GATEWAY_URL,
    DEFAULT_PROBE_RUN_ID,
    DEFAULT_PROBE_SNAPSHOT_FILENAME,
    DEFAULT_PROBE_THRESHOLD_MS,
    replay_cortensor_probe_snapshot,
    run_cortensor_probe,
)
from minion_forge.exporter import ExportError, export_plugin_bundle
from minion_forge.ui.server import serve_studio
from minion_forge.workflow import list_saved_traces, run_forge_workflow


_HOST_OS = os.name
_WIN_DRIVE_PREFIX_RE = re.compile(r"^[A-Za-z]:[\\/]")
_WIN_ABS_PATH_RE = re.compile(r"(?:(?<=^)|(?<=[\s'\"(\[=,]))[A-Za-z]:[\\/](?!/)[^\s'\",;)\]]*")
_UNC_PATH_RE = re.compile(r"\\\\[^\s'\",;)\]]+")
_POSIX_ABS_PATH_RE = re.compile(r"(?:(?<=^)|(?<=[\s'\"(\[=,]))/(?:[^\s'\",;)\]]+)")


def _extract_safe_leaf(raw_path: str) -> str:
    """Extract a clean basename across Windows, UNC, and POSIX path formats."""
    cleaned = raw_path.replace("\\", "/").rstrip("/")
    if not cleaned:
        return ""
    leaf = cleaned.rsplit("/", 1)[-1]
    if len(leaf) == 2 and leaf[1] == ":" and leaf[0].isalpha():
        return ""
    return leaf


def _format_cli_path(raw_path: str) -> str:
    """Display workspace-relative paths cleanly and redact host prefixes otherwise."""
    is_win_drive = bool(_WIN_DRIVE_PREFIX_RE.match(raw_path))
    is_unc = raw_path.startswith("\\\\")
    is_posix_abs = raw_path.startswith("/")
    foreign_abs = (
        (_HOST_OS != "nt" and (is_win_drive or is_unc))
        or (_HOST_OS == "nt" and (is_posix_abs or is_unc))
    )
    if not foreign_abs:
        try:
            rel = Path(raw_path).resolve().relative_to(Path.cwd().resolve())
            return "." if rel == Path(".") else f"./{rel.as_posix()}"
        except (OSError, ValueError):
            pass

    redacted = redact_paths(raw_path)
    has_drive = bool(_WIN_DRIVE_PREFIX_RE.match(redacted)) or (
        len(redacted) == 2 and redacted[1] == ":" and redacted[0].isalpha()
    )
    still_abs = (
        Path(redacted).is_absolute()
        or redacted.startswith("/")
        or redacted.startswith("\\")
        or has_drive
    )
    if still_abs:
        leaf = _extract_safe_leaf(raw_path)
        return f"<OUTSIDE_WORKSPACE>/{leaf}" if leaf else "<OUTSIDE_WORKSPACE>"
    return redacted.replace("\\", "/")


def _sanitize_cli_error(text: str, *, known_paths: Sequence[str] = ()) -> str:
    """Redact host paths and user directories from CLI error messages."""
    cleaned = text
    variants: list[tuple[str, str]] = []
    for raw_p in known_paths:
        if not raw_p:
            continue
        replacement = _format_cli_path(raw_p)
        candidates = [raw_p]
        try:
            candidates.append(str(Path(raw_p).resolve()))
        except OSError:
            pass
        for cand in candidates:
            for item in (cand, cand.replace("\\", "/"), cand.replace("\\", "\\\\")):
                if len(item) >= 3:
                    variants.append((item, replacement))
    variants.sort(key=lambda pair: len(pair[0]), reverse=True)
    for raw_variant, replacement in variants:
        cleaned = cleaned.replace(raw_variant, replacement)
    cleaned = redact_paths(cleaned)
    cleaned = _WIN_ABS_PATH_RE.sub("<HOST_PATH>", cleaned)
    cleaned = _UNC_PATH_RE.sub("<HOST_PATH>", cleaned)
    return _POSIX_ABS_PATH_RE.sub("<HOST_PATH>", cleaned)


@contextmanager
def _cli_logging_guard(*, verbose: bool) -> Iterator[None]:
    """Suppress verbose OpenMinion runtime INFO logs on CLI stderr unless --verbose is passed."""
    prev_env = os.environ.get("OPENMINION_LOG_LEVEL")
    root_logger = logging.getLogger()
    om_logger = logging.getLogger("openminion")
    prev_root_level = root_logger.level
    prev_om_level = om_logger.level
    saved_handlers: list[tuple[logging.Handler, int]] = []
    for handler in [*root_logger.handlers, *om_logger.handlers]:
        if (
            isinstance(handler, logging.StreamHandler)
            and not isinstance(handler, logging.FileHandler)
            and "LogCapture" not in type(handler).__name__
        ):
            saved_handlers.append((handler, handler.level))

    if not verbose:
        os.environ["OPENMINION_LOG_LEVEL"] = "ERROR"
        root_logger.setLevel(logging.ERROR)
        om_logger.setLevel(logging.ERROR)
        for handler, _ in saved_handlers:
            handler.setLevel(logging.ERROR)
    try:
        yield
    finally:
        if prev_env is None:
            os.environ.pop("OPENMINION_LOG_LEVEL", None)
        else:
            os.environ["OPENMINION_LOG_LEVEL"] = prev_env
        root_logger.setLevel(prev_root_level)
        om_logger.setLevel(prev_om_level)
        for handler, old_level in saved_handlers:
            handler.setLevel(old_level)


def _sanitize_cli_export_summary(summary: dict[str, Any]) -> dict[str, Any]:
    """Strip host-specific absolute paths from CLI export stdout summaries."""
    sanitized = dict(summary)
    if "output_path" in sanitized:
        sanitized["output_path"] = _format_cli_path(str(sanitized["output_path"]))
    if "bundle_dir" in sanitized:
        sanitized["bundle_dir"] = _format_cli_path(str(sanitized["bundle_dir"]))
    if isinstance(sanitized.get("files"), list):
        slug = str(sanitized.get("plugin_slug") or "").strip("/")
        sanitized["files"] = [
            f"{slug}/{Path(str(item)).name}" if slug else Path(str(item)).name
            for item in sanitized["files"]
        ]
    return sanitized


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="minion-forge",
        description="MinionForge — OpenMinion 0.1 plugin forge, Windows audit & verification studio",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    forge_p = sub.add_parser("forge", help="Run the 5-stage self-healing MinionForge OpenMinion workflow")
    forge_p.add_argument("--goal", required=True, help="Builder goal for the forged plugin")
    forge_p.add_argument("--slug", default=None, help="Optional snake_case plugin slug")
    forge_p.add_argument("--mode", choices=["auto", "live", "echo"], default="auto")
    forge_p.add_argument("--model", default=None, help="Override model name")
    forge_p.add_argument("--base-url", default=None, help="Override OpenAI-compatible base URL")
    forge_p.add_argument("--runs-dir", default=str(DEFAULT_RUNS_DIR))
    forge_p.add_argument("--save-sample", action="store_true", help="Also write runs/sample_trace.json on completion")
    forge_p.add_argument(
        "--interactive-approve",
        action="store_true",
        help="Prompt on stdin for explicit human ALLOW/DENY before writing & verifying forged code",
    )
    forge_p.add_argument(
        "--verbose",
        action="store_true",
        help="Show verbose OpenMinion runtime logs on stderr",
    )

    audit_p = sub.add_parser("audit", help="Display the 10-block OpenMinion Windows audit summary")
    audit_p.add_argument("--report-path", default=str(DEFAULT_AUDIT_REPORT_PATH))

    ui_p = sub.add_parser("ui", help="Launch the zero-dependency MinionForge Web Studio")
    ui_p.add_argument("--host", default="127.0.0.1")
    ui_p.add_argument("--port", type=int, default=8765)
    ui_p.add_argument("--runs-dir", default=str(DEFAULT_RUNS_DIR))

    replay_p = sub.add_parser("replay", help="Print a saved sanitized MinionForge trace summary")
    replay_p.add_argument("--trace", default=str(DEFAULT_SAMPLE_TRACE_PATH))
    replay_p.add_argument("--runs-dir", default=str(DEFAULT_RUNS_DIR))

    export_p = sub.add_parser("export", help="Export a verified OpenMinion plugin bundle to a directory or .zip archive")
    export_p.add_argument("--run-id", required=True, help="Completed MinionForge run_id to export")
    export_p.add_argument("--out", required=True, help="Destination plugin root directory or .zip file path")
    export_p.add_argument("--runs-dir", default=str(DEFAULT_RUNS_DIR))

    probe_p = sub.add_parser(
        "cortensor-probe",
        help="Probe public read-only Cortensor telemetry and evaluate gateway HTTP RTT using a forged plugin",
    )
    probe_p.add_argument(
        "--run-id",
        default=None,
        help=f"Completed latency plugin run_id (live default: {DEFAULT_PROBE_RUN_ID}; snapshot default: recorded plugin.run_id)",
    )
    probe_p.add_argument("--runs-dir", default=str(DEFAULT_RUNS_DIR))
    probe_p.add_argument("--gateway-url", default=DEFAULT_CORTENSOR_GATEWAY_URL, help="Cortensor gateway base URL")
    probe_p.add_argument("--samples", type=int, default=4, help="Sequential /health HTTP RTT sample count (1-10)")
    probe_p.add_argument("--timeout", type=float, default=10.0, help="Per-request HTTP timeout in seconds (1-30)")
    probe_p.add_argument(
        "--probe-threshold-ms",
        type=float,
        default=None,
        help=f"Gateway RTT healthy threshold in ms (default: {DEFAULT_PROBE_THRESHOLD_MS})",
    )
    probe_p.add_argument("--save", action="store_true", help="Save sanitized snapshot to runs/cortensor_live_probe.json")
    probe_p.add_argument("--out", default=None, help="Optional custom JSON path to save the live probe snapshot")
    probe_p.add_argument("--from-snapshot", default=None, help="Replay a saved probe snapshot offline in APIRuntime")
    probe_p.add_argument("--verbose", action="store_true", help="Show verbose OpenMinion runtime logs on stderr")

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)

    if args.command == "forge":
        approval_mode = "interactive" if args.interactive_approve else "policy_auto"
        try:
            with _cli_logging_guard(verbose=bool(args.verbose)):
                artifacts = run_forge_workflow(
                    goal=args.goal,
                    mode=args.mode,
                    plugin_slug=args.slug,
                    model_override=args.model,
                    base_url_override=args.base_url,
                    runs_dir=Path(args.runs_dir),
                    save_as_sample=args.save_sample,
                    approval_mode=approval_mode,
                )
        except Exception as exc:
            err_text = _sanitize_cli_error(str(exc), known_paths=(args.runs_dir,))
            print(f"minion-forge: forge failed: {err_text}", file=sys.stderr)
            return 1

        if artifacts.trace.get("status") == "approval_cancelled_eof":
            print("minion-forge: approval cancelled (EOF)", file=sys.stderr)
            return 2

        print(
            json.dumps(
                {
                    "run_id": artifacts.run_id,
                    "version": artifacts.trace.get("version", "0.3.1"),
                    "status": artifacts.trace.get("status"),
                    "mode": artifacts.trace["settings"]["mode"],
                    "model": artifacts.trace["settings"]["model"],
                    "plugin_slug": artifacts.trace["plugin_slug"],
                    "authored_by": artifacts.trace.get("authored_by"),
                    "approved": artifacts.trace.get("approved"),
                    "approval_policy": artifacts.trace.get("approval_policy"),
                    "attempts_count": len(artifacts.trace.get("attempts", [])),
                    "verification": artifacts.trace["verification"],
                    "live_activation": artifacts.trace.get("live_activation"),
                    "trace_path": artifacts.trace["memory_bundle_path"].replace("_memory_bundle.json", "_trace.json"),
                },
                indent=2,
                ensure_ascii=True,
            )
        )
        ver = artifacts.trace["verification"]
        ok = (
            artifacts.trace.get("status") == "completed"
            and ver["manifest_ok"]
            and ver["pytest_ok"]
            and ver.get("live_plugin_loaded", False)
        )
        return 0 if ok else 1

    if args.command == "audit":
        report_path = Path(args.report_path)
        if not report_path.exists():
            print(
                f"Audit report not found at {_format_cli_path(str(report_path))}. "
                "Run scripts/audit_building_blocks.py first.",
                file=sys.stderr,
            )
            return 1
        data = json.loads(report_path.read_text(encoding="utf-8"))
        print(
            f"OpenMinion {data.get('openminion_version')} on {data.get('platform')} "
            f"(Python {data.get('python_version')})"
        )
        for block in data.get("blocks", []):
            print(f"  [{block['status']}] {block['block']}")
        print(f"Findings ({len(data.get('findings', []))}):")
        for finding in data.get("findings", []):
            print(f"  - {finding['id']} ({finding['severity']}): {finding['title']}")
        return 0

    if args.command == "ui":
        serve_studio(host=args.host, port=args.port, runs_dir=Path(args.runs_dir))
        return 0

    if args.command == "replay":
        trace_path = Path(args.trace)
        if trace_path.exists():
            data = json.loads(trace_path.read_text(encoding="utf-8"))
            print(
                json.dumps(
                    {
                        "run_id": data.get("run_id"),
                        "version": data.get("version"),
                        "status": data.get("status"),
                        "authored_by": data.get("authored_by"),
                        "approval_policy": data.get("approval_policy"),
                        "goal": data.get("goal"),
                        "settings": data.get("settings"),
                        "verification": data.get("verification"),
                        "stages": [s.get("stage") for s in data.get("timeline", [])],
                    },
                    indent=2,
                    ensure_ascii=True,
                )
            )
            return 0
        traces = list_saved_traces(Path(args.runs_dir))
        print(f"Found {len(traces)} saved traces.")
        return 0

    if args.command == "export":
        try:
            summary = export_plugin_bundle(
                runs_dir=Path(args.runs_dir),
                run_id=args.run_id,
                out_path=Path(args.out),
            )
        except (ExportError, OSError) as exc:
            err_text = _sanitize_cli_error(str(exc), known_paths=(args.out, args.runs_dir))
            print(f"minion-forge: export failed: {err_text}", file=sys.stderr)
            return 1
        print(json.dumps(_sanitize_cli_export_summary(summary), indent=2, ensure_ascii=True))
        return 0

    if args.command == "cortensor-probe":
        if args.from_snapshot and (args.save or args.out):
            print(
                "minion-forge: cortensor-probe failed: --from-snapshot cannot be combined with --save or --out.",
                file=sys.stderr,
            )
            return 1
        if args.save and args.out:
            print(
                "minion-forge: cortensor-probe failed: --save cannot be combined with --out.",
                file=sys.stderr,
            )
            return 1

        runs_dir_path = Path(args.runs_dir)
        save_path: Path | None = None
        if args.out:
            save_path = Path(args.out)
        elif args.save:
            save_path = runs_dir_path / DEFAULT_PROBE_SNAPSHOT_FILENAME

        known_paths = [
            args.runs_dir,
            args.from_snapshot or "",
            args.out or "",
            str(save_path) if save_path is not None else "",
        ]
        try:
            with _cli_logging_guard(verbose=bool(args.verbose)):
                if args.from_snapshot:
                    report = replay_cortensor_probe_snapshot(
                        snapshot_path=Path(args.from_snapshot),
                        runs_dir=runs_dir_path,
                        run_id=args.run_id,
                        probe_threshold_ms=args.probe_threshold_ms,
                    )
                    stdout_payload = dict(report)
                    stdout_payload["snapshot_source"] = _format_cli_path(args.from_snapshot)
                    print(json.dumps(stdout_payload, indent=2, ensure_ascii=True))
                    return 1 if int(report["health"].get("samples_succeeded") or 0) == 0 else 0

                report = run_cortensor_probe(
                    runs_dir=runs_dir_path,
                    run_id=(args.run_id or DEFAULT_PROBE_RUN_ID),
                    gateway_url=args.gateway_url,
                    samples=args.samples,
                    timeout=args.timeout,
                    probe_threshold_ms=(
                        args.probe_threshold_ms
                        if args.probe_threshold_ms is not None
                        else DEFAULT_PROBE_THRESHOLD_MS
                    ),
                    save_path=save_path,
                )
        except (CortensorProbeError, ExportError, OSError, ValueError) as exc:
            err_text = _sanitize_cli_error(str(exc), known_paths=known_paths)
            print(f"minion-forge: cortensor-probe failed: {err_text}", file=sys.stderr)
            return 1

        stdout_payload = dict(report)
        if save_path is not None:
            stdout_payload["saved_path"] = _format_cli_path(str(save_path))
        print(json.dumps(stdout_payload, indent=2, ensure_ascii=True))
        return 1 if int(report["health"].get("samples_succeeded") or 0) == 0 else 0

    return 1

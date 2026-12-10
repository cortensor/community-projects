from __future__ import annotations

import json
import time
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path

from .agent import run_triage, write_offline_config
from .diagnostics import DiagnosticsReport
from .receipt import (
    build_receipt,
    default_receipt_path,
    receipt_to_markdown,
    write_receipt,
)
from .store import IssueStore

LEARNINGS_FILE = Path(__file__).resolve().parents[2] / "docs" / "WHAT-WE-LEARNED.md"
LIVE_REPORT = Path(__file__).resolve().parents[2] / "reports" / "diagnostics-live.json"
OFFLINE_REPORT = Path(__file__).resolve().parents[2] / "reports" / "diagnostics-echo.json"


@dataclass(frozen=True)
class DemoOptions:
    fixtures: Path
    reports: Path
    config: Path | None
    issue: str
    model: str | None
    timeout_seconds: float | None
    live: bool
    command: str


def _banner(step: str, title: str, started: float) -> None:
    elapsed = int(time.monotonic() - started)
    print()
    print(f"=== step {step} | {title} | {elapsed // 60}:{elapsed % 60:02d} ===")
    print()


def _print_corpus(store: IssueStore) -> None:
    for issue in store.list():
        print(issue.summary_line())


def _print_decision(run: object, receipt_payload: dict[str, object] | None) -> None:
    decision = getattr(run, "decision", None)
    if decision is None:
        return
    print(decision.to_markdown())
    links = receipt_payload.get("evidence_links") if receipt_payload else None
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


def _print_report_header(path: Path) -> None:
    report = DiagnosticsReport.from_dict(json.loads(path.read_text(encoding="utf-8")))
    print("\n".join(report.to_markdown().splitlines()[:12]))


def _print_learnings() -> None:
    if not LEARNINGS_FILE.exists():
        print(f"{LEARNINGS_FILE} is missing")
        return
    for line in LEARNINGS_FILE.read_text(encoding="utf-8").splitlines():
        if line.startswith("## "):
            print(line)


def _run_once(
    store: IssueStore,
    config_path: Path,
    live: bool,
    options: DemoOptions,
) -> tuple[object, Path | None, dict[str, object] | None]:
    run = run_triage(
        store,
        config_path,
        options.issue,
        model=options.model,
        structured=live,
        timeout_seconds=options.timeout_seconds,
    )
    moment = datetime.now(UTC)
    issue_row = store.require(options.issue)
    receipt_payload = build_receipt(
        run,
        issue_row,
        mode="live" if live else "offline",
        config_path=config_path,
        command=options.command,
        moment=moment,
    )
    receipt_path = write_receipt(
        receipt_payload, default_receipt_path(options.reports, options.issue, moment)
    )
    return run, receipt_path, receipt_payload


def run_demo(options: DemoOptions) -> int:
    started = time.monotonic()
    store = IssueStore.from_file(options.fixtures)

    _banner("1/5", "the corpus and the one command", started)
    _print_corpus(store)

    live = options.live
    config_path = options.config
    if live and config_path is None:
        print("live mode needs --config; falling back to the offline echo provider")
        live = False
    if live and config_path is not None and not config_path.exists():
        print(f"{config_path} does not exist; falling back to the offline echo provider")
        live = False
    if not live:
        config_path = config_path or (options.reports.parent / ".openminion" / "agents.json")
        if not config_path.exists():
            write_offline_config(config_path)
    if config_path is None:
        raise SystemExit("no config file is available for the demo run")

    _banner("2/5", f"a model backed run ({'live' if live else 'offline'})", started)
    if not live:
        print(
            "the echo provider answers with plain text, so the structured output check is "
            "skipped here. That failure is recorded as a failed probe in the offline report."
        )
    run, receipt_path, receipt_payload = _run_once(store, Path(config_path), live, options)
    print(f"issue {getattr(run, 'issue_id', options.issue)}")
    print(f"  mode     {'live' if live else 'offline'}")
    print(f"  provider {getattr(run, 'provider', 'unknown')} / {getattr(run, 'model', 'unknown')}")
    print(f"  session   {getattr(run, 'session_id', None)}")
    print(f"  run id    {getattr(run, 'run_id', None)}")
    print(f"  state     {getattr(run, 'run_state', None)}")
    print(f"  tools     {getattr(run, 'tools', [])}")
    print(f"  stats     {getattr(run, 'stats', {})}")
    error = getattr(run, "error", None)
    if error:
        print(f"  error     [{getattr(run, 'error_kind', 'error')}] {error}")
    _print_decision(run, receipt_payload)
    if receipt_path is not None:
        print(f"  receipt   {receipt_path}")

    _banner("3/5", "the same run as evidence", started)
    if receipt_path is not None:
        print(receipt_to_markdown(receipt_payload or {}))

    _banner("4/5", "the diagnostics report", started)
    report_path = LIVE_REPORT if live and LIVE_REPORT.exists() else OFFLINE_REPORT
    if report_path.exists():
        print(f"report {report_path}")
        _print_report_header(report_path)
    else:
        print("no diagnostics report was recorded; run `openminion-triage probe` first")

    _banner("5/5", "what we learned", started)
    _print_learnings()

    elapsed = int(time.monotonic() - started)
    print()
    print(f"demo finished in {elapsed // 60}:{elapsed % 60:02d}")
    return 0 if getattr(run, "error", None) is None else 1

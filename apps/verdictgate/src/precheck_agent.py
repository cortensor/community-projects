"""VerdictGate CLI for an agent precheck, a tool-only demo, or offline replay."""

from __future__ import annotations

import argparse
from datetime import datetime, timezone
from pathlib import Path
import sys
import time
from uuid import uuid4

import openminion
from openminion import TurnTimeoutError

from .agent import DEFAULT_AGENT_TIMEOUT, DEFAULT_PROVIDER_TIMEOUT, Execution, MODEL_TAGS, run_model
from .archive import RunPayload, read_and_verify, write_and_verify
from .models import DEFAULT_BUDGET, RunInputs, atomic_amount
from .tools import ToolEvent, Workflow


def _show_tool(event: ToolEvent) -> None:
    status = f"  HTTP {event.status}" if event.status is not None else ""
    decision = f"  decision={event.decision}" if event.decision else ""
    print(f"  {event.name:<28} {event.disposition}{status}{decision}  [{event.reason}]", flush=True)


def _run(args: argparse.Namespace) -> int:
    started_at = datetime.now(timezone.utc)
    started = time.monotonic()
    run_id = f"{started_at:%Y%m%dT%H%M%SZ}-{uuid4().hex[:12]}"
    inputs = RunInputs(
        target=args.target.strip(), budget_atomic=atomic_amount(args.budget_atomic, allow_zero=True),
        source="live" if args.live else "fixture", fixture=None if args.live else args.fixture,
    )
    source = inputs.source if args.live else f"fixture/{inputs.fixture}"
    print(
        f"VerdictGate  |  {'model-backed' if args.mode == 'agent' else 'tool-only'}  |  {source}\n"
        f"Target {inputs.target}  |  budget {inputs.budget_atomic} atomic USDC  "
        f"|  OpenMinion {openminion.__version__}",
        flush=True,
    )
    if args.mode == "agent":
        print(f"Provider ollama  |  model {args.model}  |  OpenMinion Agent", flush=True)
    workflow = Workflow(inputs, on_event=_show_tool)
    execution = Execution(
        mode=args.mode,
        provider="ollama" if args.mode == "agent" else None,
        model=args.model if args.mode == "agent" else None,
    )
    try:
        if args.mode == "agent":
            run_model(
                workflow, execution, run_id, args.ollama_url, args.provider_timeout, args.agent_timeout,
            )
        else:
            while workflow.gate.next_step:
                workflow.observe(workflow.gate.next_step)
            execution.state = "completed"
    except (Exception, KeyboardInterrupt) as exc:
        execution.model_decision = workflow.decision
        if isinstance(exc, TurnTimeoutError):
            execution.error = f"TurnTimeoutError: {exc}"
        elif isinstance(exc, ValueError) and str(exc).startswith(("Ollama URL", "Local Ollama")):
            execution.error = str(exc)
        elif isinstance(exc, OSError):
            execution.error = f"{type(exc).__name__}: {getattr(exc, 'reason', None) or exc.strerror or 'I/O error'}"
        else:
            execution.error = f"{type(exc).__name__}: {str(exc)[:360]}"
    payload = RunPayload(
        run_id=run_id, started_at=started_at, finished_at=datetime.now(timezone.utc),
        duration_ms=round((time.monotonic() - started) * 1000),
        sdk_version=openminion.__version__, inputs=inputs, execution=execution,
        tool_calls=workflow.events, observations=workflow.gate.snapshots, record=workflow.gate.report,
    )
    path = args.out or Path("runs") / f"run-{run_id}.json"
    archive = write_and_verify(path, payload)
    record = archive.payload.record
    saved = archive.payload.execution
    if saved.state == "failed":
        print(f"FAIL-VISIBLE  |  {saved.error}", file=sys.stderr, flush=True)
        print(f"Action HOLD  |  observed gate {record.outcome.upper()}  |  {record.reason}", flush=True)
    else:
        print(f"Gate {record.outcome.upper()}  |  {record.reason}  |  {record.detail}", flush=True)
    if record.catalog:
        print(
            f"Catalog quote {record.catalog.amount_atomic} atomic  |  {record.catalog.network}  "
            f"|  {record.catalog.scheme}",
            flush=True,
        )
    if record.challenge:
        print(
            f"402 quote {record.challenge.amount_atomic} atomic  |  {record.challenge.network}  "
            f"|  {record.challenge.scheme}",
            flush=True,
        )
    if saved.model_decision and saved.agent_trace:
        print(
            f"Model judgment {saved.model_decision}  |  OpenMinion {saved.sdk_interface}  "
            f"|  {saved.agent_trace.llm_calls} SDK model calls, {saved.agent_trace.output_tokens} output tokens",
            flush=True,
        )
    if saved.sdk_run_id:
        print(f"SDK run {saved.sdk_run_state}  |  {saved.sdk_run_id}", flush=True)
    print("Payment sent: false  |  risk score: null", flush=True)
    print(f"Verified by read-back and replay  |  {path}  |  {payload.duration_ms / 1000:.2f}s", flush=True)
    print(f"sha256 {archive.sha256}", flush=True)
    if saved.state == "failed":
        return 2
    return 0 if record.outcome == "clear" else 1


def main(argv: list[str] | None = None) -> int:
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "replay":
        parser = argparse.ArgumentParser(prog="python -m src.precheck_agent replay")
        parser.add_argument("archive", type=Path)
        parser.add_argument("--expect-sha256")
        args = parser.parse_args(argv[1:])
        try:
            archive = read_and_verify(args.archive, expected_sha256=args.expect_sha256)
        except (ValueError, OSError) as exc:
            print(f"REPLAY FAILED  |  {exc}", file=sys.stderr)
            return 2
        run = archive.payload
        source = run.inputs.source if run.inputs.source == "live" else f"fixture/{run.inputs.fixture}"
        print(f"REPLAY VERIFIED  |  {source}  |  {run.execution.mode}/{run.execution.state}")
        if run.execution.state == "failed":
            print("Action HOLD  |  archived execution failed")
        print(f"Gate {run.record.outcome.upper()}  |  {run.record.reason}  |  {run.record.detail}")
        print(f"sha256 {archive.sha256}")
        return 0

    parser = argparse.ArgumentParser(description="VerdictGate unpaid x402 precheck")
    parser.add_argument("target", nargs="?", default="USDC")
    parser.add_argument("--mode", choices=["demo", "agent"], default="demo")
    source_group = parser.add_mutually_exclusive_group()
    source_group.add_argument("--live", action="store_true", help="Probe the owned Verdict API once")
    source_group.add_argument("--fixture", choices=["match", "price-mismatch", "garbage", "down"], default="match")
    parser.add_argument("--budget-atomic", default=str(DEFAULT_BUDGET))
    parser.add_argument("--model", choices=MODEL_TAGS, default=MODEL_TAGS[0])
    parser.add_argument("--ollama-url", default="http://127.0.0.1:11434")
    parser.add_argument(
        "--provider-timeout", type=int, choices=range(10, 301), default=DEFAULT_PROVIDER_TIMEOUT,
        metavar="10..300", help="Seconds per Ollama request (default %(default)s)",
    )
    parser.add_argument(
        "--agent-timeout", type=int, choices=range(30, 601), default=DEFAULT_AGENT_TIMEOUT,
        metavar="30..600", help="Seconds for the Agent turn (default %(default)s)",
    )
    parser.add_argument("--out", type=Path)
    try:
        return _run(parser.parse_args(argv))
    except (ValueError, OSError) as exc:
        print(f"FAIL-VISIBLE  |  {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())

"""CLI: uv run python -m miniontest <source.py> [--yes] [--json out.json] [--trace-task-update]"""

import argparse
import contextlib
import dataclasses
import json
import logging
import sys
from pathlib import Path
from typing import Any

from openminion import ProviderError

from miniontest import pipeline, replay


def trace_task_updates() -> None:
    """Diagnostic only: print the model's task_update sidecar and why the SDK rejects it (finding F5).

    Wraps the SDK validator without changing its behaviour: errors are re-raised.
    """
    from openminion.modules.brain.loop.context import task_context as tc

    original = tc.updated_task_context

    def traced(current: Any, raw: Any, **kwargs: Any) -> Any:
        print("  [trace] task_update: " + json.dumps(raw, ensure_ascii=False)[:400])
        try:
            return original(current, raw, **kwargs)
        except Exception as exc:
            print(f"  [trace] REJECTED: {type(exc).__name__}: {str(exc)[:300]}")
            raise

    tc.updated_task_context = traced


def make_approval(auto_yes: bool):
    def approve(tool_name: str, args: dict[str, Any], approval_id: str) -> bool:
        if "new_source" in args:
            print(
                f"\n  [approval] {tool_name} wants to replace {args.get('test_name')} with:"
            )
            lines = str(args["new_source"]).splitlines()
        else:
            print(
                f"\n  [approval] {tool_name} wants to write tests/{args.get('filename')}"
            )
            lines = str(args.get("content", "")).splitlines()
        for line in lines[:12]:
            print("    | " + line)
        if len(lines) > 12:
            print(f"    | ... ({len(lines)} lines total)")
        if auto_yes:
            print("    -> auto-approved (--yes)")
            return True
        return input("    Approve? [y/N] ").strip().lower() in {"y", "yes", "s", "sim"}

    return approve


def print_report(r: pipeline.Report) -> None:
    print("\n" + "=" * 60)
    print(f" MinionTest report - {r.module}")
    print("=" * 60)
    print(f" test file   : {r.test_file}")
    print(
        f" pytest      : {r.passed} passed, {r.failed} failed (verified by pytest, not by the model)"
    )
    print(
        f" fix rounds  : {r.fix_rounds}  (tests corrected: {', '.join(r.fixed_test_bugs) or 'none'})"
    )
    if r.source_bugs:
        print(" SUSPECTED SOURCE BUGS:")
        for b in r.source_bugs:
            print(f"   - {b['test']}: {b.get('reason', '')}")
    else:
        print(" suspected source bugs: none")
    if r.spec_gaps:
        print(" SPEC GAPS (behaviour the docstring does not describe):")
        for g in r.spec_gaps:
            print(f"   - {g['test']}: {g.get('reason', '')}")
    if r.needs_review:
        print(" NEEDS HUMAN REVIEW (no verdict could quote the docstring):")
        for n in r.needs_review:
            print(f"   - {n['test']}: {n.get('reason', '')}")
    s = r.stats
    print(
        f" agent runs  : {s.agent_runs}  (SDK refusals: {s.refusals}, rate limits: {s.rate_limits})"
    )
    print(f" time        : {r.elapsed_s:.1f}s")


def main() -> int:
    parser = argparse.ArgumentParser(prog="miniontest")
    parser.add_argument("source", help="Python file to test, e.g. examples/pricing.py")
    parser.add_argument(
        "--yes", action="store_true", help="auto-approve test file writes"
    )
    parser.add_argument("--json", metavar="PATH", help="also save the report as JSON")
    parser.add_argument(
        "--verbose", action="store_true", help="show OpenMinion INFO logs"
    )
    parser.add_argument(
        "--trace-task-update", action="store_true", help="diagnostic for finding F5"
    )
    parser.add_argument(
        "--dump-http",
        action="store_true",
        help="save model request/response bodies to .debug/",
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--record",
        metavar="DIR",
        help="save this run's model responses to DIR for offline replay",
    )
    mode.add_argument(
        "--replay",
        metavar="DIR",
        help="replay a recorded run offline: no API key, no network (implies --yes)",
    )
    args = parser.parse_args()

    if not args.verbose:
        logging.disable(logging.INFO)
    if args.trace_task_update:
        trace_task_updates()
    if args.dump_http:
        from miniontest.debug import install_http_dump

        install_http_dump()

    source = Path(args.source)
    if not source.is_file():
        print(f"error: {source} not found", file=sys.stderr)
        return 2

    with contextlib.ExitStack() as stack:
        state = None
        if args.replay:
            try:
                manifest = replay.load_manifest(Path(args.replay))
            except replay.ReplayError as exc:
                print(f"error: {exc}", file=sys.stderr)
                return 2
            if manifest.get("module") != source.as_posix():
                print(
                    f"error: {args.replay} records {manifest.get('module')}, not {source.as_posix()}",
                    file=sys.stderr,
                )
                return 2
            print(
                f"REPLAY (offline): {len(manifest['calls'])} model responses recorded "
                f"{manifest.get('recorded_at')} with {manifest.get('model')}, openminion "
                f"{manifest.get('openminion')}. The pipeline, tools, guards and pytest run for real.\n"
            )
            state = stack.enter_context(replay.replaying(Path(args.replay)))
        elif args.record:
            stack.enter_context(
                replay.recording(
                    Path(args.record),
                    module=source.as_posix(),
                    model=replay.configured_model(),
                )
            )
        try:
            report = pipeline.test(source, make_approval(args.yes or bool(args.replay)))
        except (ProviderError, RuntimeError) as exc:
            if state is not None and state.error:
                print(f"replay stopped: {state.error}", file=sys.stderr)
            elif isinstance(exc, ProviderError):
                print(
                    f"provider error [{exc.code}]: {pipeline.redact(exc.message)}",
                    file=sys.stderr,
                )
            else:
                print(f"MinionTest failed: {exc}", file=sys.stderr)
            return 1
        if state is not None:
            print(
                f"\nreplay: served {state.served}/{state.total} recorded responses, no network used"
            )

    print_report(report)
    if args.json:
        Path(args.json).write_text(
            json.dumps(dataclasses.asdict(report), indent=2), encoding="utf-8"
        )
        print(f" saved       : {args.json}")
    return 0 if not report.source_bugs and report.failed == 0 else 3


if __name__ == "__main__":
    raise SystemExit(main())

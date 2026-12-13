"""gauntlet command line."""

from __future__ import annotations

import argparse
import sys

STATUS_COLOR = {"pass": "\033[32m", "fail": "\033[31m", "error": "\033[33m", "skip": "\033[90m"}
RESET = "\033[0m"


def _paint(status: str) -> str:
    if not sys.stdout.isatty():
        return status.upper()
    return f"{STATUS_COLOR.get(status, '')}{status.upper():5}{RESET}"


def cmd_targets(args) -> int:
    from .targets import all_targets

    for t in all_targets():
        state = "ready" if t.has_credentials() else f"needs {t.key_env}"
        print(f"{t.id:18} {t.model:24} {t.network:12} {state}")
    return 0


def cmd_probes(args) -> int:
    from .probes import BLOCKS, REGISTRY

    for block in BLOCKS:
        print(f"\n{block}")
        for spec in REGISTRY.values():
            if spec.block == block:
                model = "" if spec.needs_model else "  (no model needed)"
                print(f"  {spec.id:42} {spec.title}{model}")
    return 0


def cmd_run(args) -> int:
    from . import runner

    probes = [p for p in (args.probes or "").split(",") if p]
    targets = args.target or ["echo"]
    exit_code = 0
    for target_id in targets:
        print(f"\n▶ {target_id}")

        def show(event):
            if event["event"] == "probe_result":
                print(
                    f"  {_paint(event['status'])} {event['probe_id']:42} {event['latency_ms']/1000:6.1f}s  {event['detail'][:90]}"
                )
            elif event["event"] == "finished" and event.get("error"):
                print(f"  run failed: {event['error']}")

        try:
            run_id = runner.start_run(
                target_id,
                probes=probes,
                turn_timeout=args.turn_timeout,
                on_event=show,
                retry=args.retry,
            )
        except RuntimeError as exc:
            print(f"  {exc}")
            exit_code = 2
            continue
        from . import store

        run = store.get_run(run_id)
        counts: dict[str, int] = {}
        for r in run["results"]:
            counts[r["status"]] = counts.get(r["status"], 0) + 1
        print(f"  run {run_id}: " + ", ".join(f"{v} {k}" for k, v in sorted(counts.items())))
        if counts.get("fail") or counts.get("error"):
            exit_code = max(exit_code, 1)
    return exit_code


def cmd_triage(args) -> int:
    from . import store
    from .triage import triage

    def approve(tool_name, info, approval_id):
        if args.yes:
            return True
        answer = input(f"\nSave bug draft '{info['title']}'? [y/N] ").strip().lower()
        return answer in ("y", "yes")

    def step(name, text):
        print(f"[{name}] {text}")

    if args.probe:
        pairs = [(args.run, args.probe)]
    else:
        run = store.get_run(args.run)
        pairs = [(args.run, r["probe_id"]) for r in run["results"] if r["status"] in ("fail", "error")]
    from openminion import ProviderError

    from .redact import redact

    code = 0
    for run_id, probe_id in pairs:
        print(f"\n=== {probe_id}")
        try:
            finding_id = triage(run_id, probe_id, approval=approve, on_step=step)
        except ProviderError as exc:
            print(f"triage stopped: the triage model's provider failed ({redact(str(exc))[:300]})")
            code = 2
            continue
        print(f"finding #{finding_id} stored")
    return code


def cmd_report(args) -> int:
    from pathlib import Path

    from .report import building_blocks_markdown

    text = building_blocks_markdown()
    Path(args.out).write_text(text)
    print(f"wrote {args.out}")
    return 0


def cmd_issues(args) -> int:
    from . import known_issues

    if args.action == "sync":
        print(f"indexed {known_issues.sync()} issues")
    else:
        for hit in known_issues.search(" ".join(args.query)):
            print(f"#{hit['number']:<5} {hit['score']:6.2f} [{hit['state']}] {hit['title']}")
    return 0


def cmd_publish(args) -> int:
    from pathlib import Path

    from .publish import publish

    counts = publish(Path(args.out))
    print(f"wrote {args.out}: {counts['runs']} runs, {counts['findings']} findings")
    return 0


def cmd_serve(args) -> int:
    import uvicorn

    print(f"Gauntlet dashboard: http://{args.host}:{args.port}")
    uvicorn.run("gauntlet.server:app", host=args.host, port=args.port, log_level="warning")
    return 0


def main(argv: list[str] | None = None) -> int:
    from .targets import load_dotenv

    load_dotenv()
    parser = argparse.ArgumentParser(prog="gauntlet", description=__doc__)
    sub = parser.add_subparsers(dest="cmd", required=True)

    sub.add_parser("targets", help="list model targets and key status").set_defaults(fn=cmd_targets)
    sub.add_parser("probes", help="list every probe by building block").set_defaults(fn=cmd_probes)

    p = sub.add_parser("run", help="run probes against one or more targets")
    p.add_argument("--target", action="append", help="target id (repeatable); default echo")
    p.add_argument("--probes", help="comma-separated probe ids or block names")
    p.add_argument("--turn-timeout", type=float, default=150.0)
    p.add_argument("--retry", metavar="RUN_ID", help="rerun only that run's errored probes, in place")
    p.set_defaults(fn=cmd_run)

    p = sub.add_parser("triage", help="triage failed probes from a run")
    p.add_argument("--run", required=True)
    p.add_argument("--probe", help="one probe id; default all failures in the run")
    p.add_argument("--yes", action="store_true", help="approve saving drafts without asking")
    p.set_defaults(fn=cmd_triage)

    p = sub.add_parser("report", help="write the Building Blocks Tested markdown")
    p.add_argument("--out", default="BUILDING_BLOCKS_TESTED.md")
    p.set_defaults(fn=cmd_report)

    p = sub.add_parser("issues", help="sync or search the local OpenMinion issue index")
    p.add_argument("action", choices=["sync", "search"])
    p.add_argument("query", nargs="*")
    p.set_defaults(fn=cmd_issues)

    p = sub.add_parser("publish", help="export the dashboard and results as a static site")
    p.add_argument("--out", default="site")
    p.set_defaults(fn=cmd_publish)

    p = sub.add_parser("serve", help="start the dashboard")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8787)
    p.set_defaults(fn=cmd_serve)

    args = parser.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    raise SystemExit(main())

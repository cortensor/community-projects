"""Command line entry point: ``andal gateway|setup|bench|report|doctor``."""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

from . import gateway as G
from . import omconfig

HOME = Path(os.environ.get("ANDAL_HOME", ".andal"))


def cmd_gateway(args) -> int:
    cfg = G.load_config(args.config)
    if args.listen:
        cfg["listen"] = args.listen
    server = G.serve(cfg)
    print(f"andal gateway on http://{cfg['listen']}/v1  ledger={cfg['ledger']}", flush=True)
    print("aliases: " + ", ".join(cfg["models"]) + "  (prefix raw/ for the unrepaired baseline)", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    return 0


def cmd_setup(args) -> int:
    cfg = G.load_config(args.config)
    aliases = args.models or list(cfg["models"])
    path = omconfig.write_agents(HOME, f"http://{cfg['listen']}/v1", aliases)
    print(f"wrote {path}")
    for a in aliases:
        print(f"  {omconfig.agent_id(a, False)}  /  {omconfig.agent_id(a, True)}")
    return 0


def cmd_bench(args) -> int:
    import json
    import time

    import httpx

    from . import bench, report

    cfg = G.load_config(args.config)
    url = f"http://{cfg['listen']}"
    try:
        httpx.get(url + "/health", timeout=3).raise_for_status()
    except httpx.HTTPError:
        print(f"gateway not reachable at {url}; start it first: andal gateway", file=sys.stderr)
        return 2
    aliases = args.models or ["gpt-oss-20b", "gemma4", "qwen3.5-9b", "gpt-oss-120b"]
    omconfig.write_agents(HOME, f"{url}/v1", aliases)
    tasks = args.tasks or list(bench.TASKS)
    out_dir = Path(args.out or f"runs/bench/{time.strftime('%Y%m%d-%H%M%S')}")
    started = time.time()
    bench.orchestrate(aliases, args.arms, tasks, args.runs, out_dir, HOME)
    # keep the ledger slice for this bench next to the results: the evidence travels together
    ledger = Path(cfg["ledger"])
    lines = [l for l in ledger.read_text(encoding="utf-8").splitlines()
             if l.strip() and json.loads(l).get("t", 0) >= started] if ledger.exists() else []
    with (out_dir / "ledger.jsonl").open("a", encoding="utf-8") as fh:  # benches can be run in chunks
        fh.write("".join(l + "\n" for l in lines))
    path = report.write(out_dir, out_dir / "ledger.jsonl")
    print(path.read_text(encoding="utf-8"))
    return 0


def cmd_report(args) -> int:
    from . import report

    d = Path(args.dir)
    path = report.write(d, d / "ledger.jsonl")
    print(path.read_text(encoding="utf-8"))
    return 0


def cmd_doctor(args) -> int:
    import json

    from . import doctor

    cfg = G.load_config(args.config)
    diag = doctor.diagnose(doctor.load(args.ledger or cfg["ledger"]))
    print(json.dumps(diag, indent=1) if args.json else doctor.render(diag))
    return 0


def cmd_lint(args) -> int:
    import json

    from . import lint

    found = lint.scan(args.path)
    if args.json:
        print(json.dumps(lint.as_dicts(found), indent=1))
    for f in [] if args.json else found:
        print(f"{f.file}:{f.line}: {f.severity}: [{f.rule}] {f.message}\n    ref: {f.ref}\n    fix: {f.fix}")
    if not args.json:
        print(f"{len(found)} finding(s)")
    return 1 if any(f.severity == "error" for f in found) else 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="andal", description=__doc__)
    p.add_argument("--config", default="andal.json", help="gateway config (optional)")
    sub = p.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("gateway", help="run the reliability gateway")
    g.add_argument("--listen", default=None)
    g.set_defaults(fn=cmd_gateway)

    s = sub.add_parser("setup", help="write OpenMinion agents that use the gateway")
    s.add_argument("models", nargs="*", help="gateway aliases (default: all)")
    s.set_defaults(fn=cmd_setup)

    b = sub.add_parser("bench", help="run the conformance bench (gateway must be running)")
    b.add_argument("--models", nargs="*", default=None, help="gateway aliases")
    b.add_argument("--arms", nargs="*", default=["raw", "andal"])
    b.add_argument("--tasks", nargs="*", default=None)
    b.add_argument("--runs", type=int, default=3)
    b.add_argument("--out", default=None)
    b.set_defaults(fn=cmd_bench)

    r = sub.add_parser("report", help="re-render REPORT.md from a bench directory (offline)")
    r.add_argument("dir")
    r.set_defaults(fn=cmd_report)

    d = sub.add_parser("doctor", help="diagnose models from the gateway ledger and suggest a profile")
    d.add_argument("--ledger", default=None)
    d.add_argument("--json", action="store_true")
    d.set_defaults(fn=cmd_doctor)

    li = sub.add_parser("lint", help="static checks for OpenMinion agent projects")
    li.add_argument("path", nargs="?", default=".")
    li.add_argument("--json", action="store_true")
    li.set_defaults(fn=cmd_lint)

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())

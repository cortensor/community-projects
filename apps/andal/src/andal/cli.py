"""Command line entry point: ``andal gateway|setup|bench|report|doctor|lint|replay|fuzz|verify-ledger|top|otel``."""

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
    if args.apply:
        print(f"profiles written to {doctor.apply(diag, args.config)}; restart the gateway to use them")
    return 0


def cmd_replay(args) -> int:
    from . import replay

    rows = replay.replay_dir(args.traces)
    text = replay.render(rows)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)
    return 0 if all(r["matches"] for r in rows) else 1


def cmd_fuzz(args) -> int:
    from . import fuzz

    rows = fuzz.run_fuzz()
    text = fuzz.render(rows)
    if args.corpus:
        text += "\n" + fuzz.render_corpus(fuzz.field_corpus(args.corpus))
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    t = fuzz.totals(rows)
    print(f"{out}: repair rate {t['repair_rate']:.0%}, promoted {t['promoted']}, crashes {t['crashes']}, "
          f"violations {t['violations']}")
    return 1 if t["violations"] else 0


def cmd_verify_ledger(args) -> int:
    chained, legacy, problems = G.verify_ledger(args.ledger)
    print(f"{chained} hash-chained line(s), {legacy} legacy line(s) without a hash")
    for p in problems:
        print("  " + p)
    print("chain OK" if not problems else f"{len(problems)} problem(s)")
    head = G._last_ledger_hash(Path(args.ledger))
    print(f"head {head or '-'}")
    if args.anchor and head and not problems:
        # publishing the head hash (e.g. in a git commit) fixes the whole chain behind it in time:
        # any later edit to an earlier line changes every hash after it, and no longer reaches this head
        import time
        line = f"| {time.strftime('%Y-%m-%d %H:%M')} | `{args.ledger}` | {chained} | `{head}` |\n"
        anchor = Path(args.anchor)
        if not anchor.exists():
            anchor.write_text("# Ledger anchors\n\nHead hash of each committed ledger at the time it was "
                              "committed. Recompute with `andal verify-ledger <ledger>`.\n\n"
                              "| when | ledger | chained lines | head hash |\n|---|---|---|---|\n", encoding="utf-8")
        with anchor.open("a", encoding="utf-8") as fh:
            fh.write(line)
        print(f"anchored in {anchor}")
    return 1 if problems else 0


def cmd_top(args) -> int:
    from . import observe

    try:
        observe.top(args.ledger, args.interval, args.once)
    except KeyboardInterrupt:
        pass
    return 0


def cmd_otel(args) -> int:
    import json

    from . import observe

    doc = observe.otel(observe._lines(args.ledger))
    Path(args.out).parent.mkdir(parents=True, exist_ok=True)
    Path(args.out).write_text(json.dumps(doc), encoding="utf-8")
    n = len(doc["resourceSpans"][0]["scopeSpans"][0]["spans"])
    print(f"{args.out}: {n} spans (OTLP/JSON, gen_ai semantic conventions)")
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
    d.add_argument("--apply", action="store_true", help="write the suggested profiles into --config")
    d.set_defaults(fn=cmd_doctor)

    rp = sub.add_parser("replay", help="replay recorded traces offline and re-check every rescue")
    rp.add_argument("traces", help="trace directory (written with ANDAL_TRACE_DIR)")
    rp.add_argument("--out", default=None, help="also write the markdown report here")
    rp.set_defaults(fn=cmd_replay)

    fz = sub.add_parser("fuzz", help="deterministic contract fuzz of the repair layer (offline)")
    fz.add_argument("--out", default="evidence/fuzz/REPORT.md")
    fz.add_argument("--corpus", nargs="*", default=None, help="trace dirs: also replay every real recorded answer")
    fz.set_defaults(fn=cmd_fuzz)

    vl = sub.add_parser("verify-ledger", help="check the ledger's hash chain")
    vl.add_argument("ledger", nargs="?", default="runs/ledger.jsonl")
    vl.add_argument("--anchor", default=None, help="append the head hash to this markdown file")
    vl.set_defaults(fn=cmd_verify_ledger)

    tp = sub.add_parser("top", help="live per-model view of the ledger")
    tp.add_argument("ledger", nargs="?", default="runs/ledger.jsonl")
    tp.add_argument("--interval", type=float, default=2.0)
    tp.add_argument("--once", action="store_true")
    tp.set_defaults(fn=cmd_top)

    ot = sub.add_parser("otel", help="export the ledger as OpenTelemetry spans (OTLP/JSON)")
    ot.add_argument("ledger", nargs="?", default="runs/ledger.jsonl")
    ot.add_argument("--out", default="runs/otel.json")
    ot.set_defaults(fn=cmd_otel)

    li = sub.add_parser("lint", help="static checks for OpenMinion agent projects")
    li.add_argument("path", nargs="?", default=".")
    li.add_argument("--json", action="store_true")
    li.set_defaults(fn=cmd_lint)

    args = p.parse_args(argv)
    return args.fn(args)


if __name__ == "__main__":
    sys.exit(main())

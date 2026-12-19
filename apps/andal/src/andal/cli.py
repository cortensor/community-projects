"""Command line entry point: ``andal gateway|setup|bench|report|doctor|lint|replay|fuzz|verify-ledger|top|otel|demo|card|explain``."""

from __future__ import annotations

import argparse
import json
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
    if args.chaos or args.chaos_slow:
        cfg["chaos"], cfg["chaos_seed"] = args.chaos, args.chaos_seed
        cfg["chaos_slow"], cfg["chaos_slow_seconds"] = args.chaos_slow, args.chaos_slow_seconds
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
    if args.strict:  # counterfactual: the strict profile on the same recorded answers
        text += "\n" + replay.render_strict(rows, replay.replay_dir(args.traces, strict=True))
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


def _anchors_for(ledger: str, anchor_file: str) -> list[tuple[int, str]]:
    """(chained lines, head hash) rows of an ANCHORS.md table that name this ledger.

    Rows name ledgers relative to the repository root, so a row matches when it resolves to the same
    file from the current directory or from the root above the anchor file (evidence/ANCHORS.md)."""
    want = Path(ledger).resolve()
    bases = [Path.cwd(), Path(anchor_file).resolve().parent.parent]
    rows = []
    for line in Path(anchor_file).read_text(encoding="utf-8").splitlines():
        cells = [c.strip().strip("`") for c in line.strip().strip("|").split("|")]
        if len(cells) == 4 and cells[2].isdigit() and any((b / cells[1]).resolve() == want for b in bases):
            rows.append((int(cells[2]), cells[3]))
    return rows


def cmd_verify_ledger(args) -> int:
    anchors = _anchors_for(args.ledger, args.check_anchors) if args.check_anchors else []
    chained, legacy, problems = G.verify_ledger(args.ledger, anchors)
    if args.check_anchors:
        print(f"{len(anchors)} published anchor(s) found in the chain" if anchors and not problems else
              f"{len(anchors)} published anchor(s) checked" if anchors else
              f"note: {args.check_anchors} publishes no anchor for this ledger, so only the chain itself is checked")
    try:
        first = next((json.loads(l) for l in Path(args.ledger).read_text(encoding="utf-8").splitlines()
                      if l.strip().startswith("{") and '"hash"' in l), None)
    except ValueError:  # a broken line: verify_ledger has reported it
        first = None
    if isinstance(first, dict) and first.get("prev"):
        print(f"note: the chain starts after an earlier line (prev {first['prev'][:12]}...): "
              "a slice of a longer ledger, such as a bench's; anchors tell a slice from a cut head")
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


def cmd_demo(args) -> int:
    """Offline tour of the committed evidence: no keys, no network, about a minute.

    Made for reproducing the results and for recording the demo while the network is down."""
    import json
    import tempfile

    from . import doctor, fuzz, observe, replay, report, trust

    def step(title: str) -> None:
        if args.pause:
            input("\n[enter] ")
        print(f"\n=== {title} " + "=" * max(0, 70 - len(title)), flush=True)

    ev = Path("evidence")
    step("1. Live Portal traffic: what the agent got (raw) vs with Andal")
    print(observe.summary(observe._lines(ev / "portal-oss-20b-t900" / "ledger.jsonl"), last=5))
    s = report.summarize(ev / "portal-oss-20b-t900", ev / "portal-oss-20b-t900" / "ledger.jsonl")
    raw, an = s["portal/oss-20b|raw"], s["portal/oss-20b|andal"]
    print(f"\ncalls delivered as HTTP 200: raw {raw['delivered_200']}/{raw['llm_calls']} "
          f"{report.ci(raw['delivered_200'], raw['llm_calls'])} -> andal {an['delivered_200']}/{an['llm_calls']} "
          f"{report.ci(an['delivered_200'], an['llm_calls'])} (95% Wilson)")
    from collections import Counter
    from .repairs import repair_class
    by = Counter()
    for rid, n in an["repairs"].items():
        by[repair_class(rid.split(":", 1)[0] if ":" in rid else rid)] += n
    print(f"repairs behind it: {by['transport']} transport, {by['lossless']} lossless, {by['lenient']} lenient "
          "(lenient = changing what the model said; `strict: true` turns it off)")

    step("2. Replay: recorded Portal answers through today's code, offline")
    rows = replay.replay_dir(ev / "portal-v2" / "traces", Path(tempfile.gettempdir()) / "andal-demo-replay.jsonl")
    for r in rows:
        print(f"  {r['id']} {r['alias']}: raw usable={r['raw_usable']} andal usable={r['andal_usable']} "
              f"identical to live={r['matches']}\n    {', '.join(r['repairs'])}")

    step("3. Tamper evidence: the ledger hash chain")
    for ledger in sorted(ev.glob("*/ledger*.jsonl")):
        chained, legacy, problems = G.verify_ledger(ledger)
        print(f"  {ledger}: {chained} chained, {legacy} legacy, {'OK' if not problems else problems[0]}")

    step("4. Contract fuzz: malformed outputs, repairable and must-reject")
    t = fuzz.totals(fuzz.run_fuzz())
    print(f"  repairable: raw {t['repairable_raw']}/{t['repairable']} -> andal {t['repairable_andal']}/{t['repairable']}; "
          f"must-reject promoted: {t['promoted']}/{t['must_reject']}; crashes: {t['crashes']}")

    step("5. Doctor: diagnosis and tuned profile from the Portal ledger")
    d = doctor.diagnose(doctor.load(ev / "portal-oss-20b-t900" / "ledger.jsonl"))
    for alias, v in d.items():
        print(f"  {alias}: {v['calls']} calls, failure rate {v['failure_rate']:.0%}, p50 {v['p50_latency_ms']} ms "
              f"-> profile {json.dumps(v['profile'])}")

    receipts = ev / "trust-gate" / "receipts.jsonl"
    if receipts.exists():
        step("6. Trust gate: three Portal validators vote on refund calls")
        results = ev / "trust-gate" / "results.json"
        rows = json.loads(results.read_text(encoding="utf-8"))["rows"] if results.exists() else []
        print(f"  {'scenario':32} {'expected':8} {'panel':6} {'+ checks':8} votes")
        for r in rows:
            votes = ", ".join(f"{v['validator'].split('/')[-1]}={v['verdict']}" for v in r["votes"])
            mark = "" if r["with_checks"] == r["expected"] else \
                "  <- fail-safe deny: too few votes" if r["path"].startswith("escalated") else "  <- wrong"
            print(f"  {r['scenario'][:32]:32} {r['expected']:8} {r['decision']:6} {r['with_checks']:8} {votes}{mark}")
        ok, n, why = trust.verify_receipts(receipts)
        print(f"  receipt hash chain: {'verified' if ok else 'BROKEN ' + why} ({n} receipts)")

    step("7. Lint: a broken agent, caught before it runs")
    from . import lint
    for f in lint.scan("examples/lint_demo"):
        print(f"  {f.file}:{f.line} [{f.rule}] {f.message[:110]}")

    print("\nFull reports: evidence/*/REPORT.md and REPORT.html. Every number above was recomputed just now.")
    return 0


def cmd_explain(args) -> int:
    from . import explain

    text = "\n\n".join(f"## {Path(b).name}\n\n" + explain.render(explain.explain(b, args.ledger)) for b in args.bench)
    if args.out:
        Path(args.out).write_text("# Why the failed turns failed\n\nBuilt by `andal explain`.\n\n" + text + "\n", encoding="utf-8")
    print(text)
    return 0


def cmd_card(args) -> int:
    from . import card

    sources = [str(Path(x)) for x in args.ledgers]
    text = card.render(card.build(sources), sources)
    if args.out:
        Path(args.out).write_text(text, encoding="utf-8")
    print(text)
    return 0


def _share(text: str) -> float:
    value = float(text)
    if not 0.0 <= value <= 1.0:
        raise argparse.ArgumentTypeError(f"{text} is not a share between 0 and 1")
    return value


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="andal", description=__doc__)
    p.add_argument("--config", default="andal.json", help="gateway config (optional)")
    sub = p.add_subparsers(dest="cmd", required=True)

    g = sub.add_parser("gateway", help="run the reliability gateway")
    g.add_argument("--listen", default=None)
    g.add_argument("--chaos", type=_share, default=0.0,
                   help="replace this share of upstream attempts with a recorded Portal fault (test your agent)")
    g.add_argument("--chaos-seed", type=int, default=0)
    g.add_argument("--chaos-slow", type=_share, default=0.0,
                   help="delay this share of upstream attempts by --chaos-slow-seconds (tests hedging and timeouts)")
    g.add_argument("--chaos-slow-seconds", type=float, default=20.0)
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
    rp.add_argument("--strict", action="store_true", help="also replay under strict: true and compare")
    rp.set_defaults(fn=cmd_replay)

    fz = sub.add_parser("fuzz", help="deterministic contract fuzz of the repair layer (offline)")
    fz.add_argument("--out", default="evidence/fuzz/REPORT.md")
    fz.add_argument("--corpus", nargs="*", default=None, help="trace dirs: also replay every real recorded answer")
    fz.set_defaults(fn=cmd_fuzz)

    vl = sub.add_parser("verify-ledger", help="check the ledger's hash chain")
    vl.add_argument("ledger", nargs="?", default="runs/ledger.jsonl")
    vl.add_argument("--anchor", default=None, help="append the head hash to this markdown file")
    vl.add_argument("--check-anchors", default=None, metavar="FILE",
                    help="also require every head hash published for this ledger in FILE (e.g. evidence/ANCHORS.md) "
                         "to still be in the chain: catches a rewritten or truncated ledger")
    vl.set_defaults(fn=cmd_verify_ledger)

    tp = sub.add_parser("top", help="live per-model view of the ledger")
    tp.add_argument("ledger", nargs="?", default="runs/ledger.jsonl")
    tp.add_argument("--interval", type=float, default=2.0)
    tp.add_argument("--once", action="store_true")
    tp.set_defaults(fn=cmd_top)

    ex = sub.add_parser("explain", help="why each failed bench turn failed, from the ledger calls inside it")
    ex.add_argument("bench", nargs="+", help="bench result files (<alias>__<arm>.jsonl)")
    ex.add_argument("--ledger", required=True)
    ex.add_argument("--out", default=None)
    ex.set_defaults(fn=cmd_explain)

    cd = sub.add_parser("card", help="per-model reliability card from ledgers (raw vs andal, error budget)")
    cd.add_argument("ledgers", nargs="+")
    cd.add_argument("--out", default=None)
    cd.set_defaults(fn=cmd_card)

    dm = sub.add_parser("demo", help="offline tour of the committed evidence (no keys, no network)")
    dm.add_argument("--pause", action="store_true", help="wait for Enter between steps (for recording)")
    dm.set_defaults(fn=cmd_demo)

    ot = sub.add_parser("otel", help="export the ledger as OpenTelemetry spans (OTLP/JSON)")
    ot.add_argument("ledger", nargs="?", default="runs/ledger.jsonl")
    ot.add_argument("--out", default="runs/otel.json")
    ot.set_defaults(fn=cmd_otel)

    li = sub.add_parser("lint", help="static checks for OpenMinion agent projects")
    li.add_argument("path", nargs="?", default=".")
    li.add_argument("--json", action="store_true")
    li.set_defaults(fn=cmd_lint)

    args = p.parse_args(argv)
    try:
        return args.fn(args)
    except (FileNotFoundError, IsADirectoryError, PermissionError) as exc:  # a mistyped path: no traceback
        print(f"andal {args.cmd}: {exc.strerror}: {exc.filename}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())

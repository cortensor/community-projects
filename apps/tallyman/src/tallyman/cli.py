"""tallyman verify | sweep | replay | show | post | board"""
from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path


def _log(msg: str) -> None:
    print(f"[{time.strftime('%H:%M:%S')}] {msg}", flush=True)


def _prepare_runtime() -> None:
    os.environ.setdefault("OPENMINION_HOME", str(Path.cwd()))
    os.environ.setdefault("OPENMINION_DATA_ROOT", str(Path.cwd() / ".openminion"))
    # Probe authoring is iterative: lift the per-turn token (100k) and elapsed (300 s) defaults through the
    # runtime's own environment overrides. Each turn is still bounded; Tallyman continues in the same session.
    os.environ.setdefault("OPENMINION_BRAIN_MAX_TOTAL_LLM_TOKENS", "400000")
    os.environ.setdefault("OPENMINION_BRAIN_MAX_ELAPSED_MS", "900000")
    if sys.stdout.encoding and sys.stdout.encoding.lower() != "utf-8":
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass


def cmd_verify(a: argparse.Namespace) -> int:
    from .pipeline import verify
    from .report import comment_markdown
    from . import store
    parent = None
    if a.delegate:
        from .agent import clerk
        parent = clerk(a.model)
    try:
        for n in a.issues:
            v = verify(n, model=a.model, reuse_probe=not a.fresh, linux=a.linux, parent=parent,
                       against_dev=a.against_dev, log=_log)
            if a.show:
                print("\n" + comment_markdown(v, store.read_case(n)) + "\n")
    finally:
        if parent is not None:
            parent.close()
    return 0


def cmd_sweep(a: argparse.Namespace) -> int:
    from .sweep import run_sweep
    run_sweep(label=a.label, limit=a.limit, model=a.model, linux=a.linux, only=a.issues, log=_log, shards=a.shards,
              fresh=a.fresh, reverse=a.reverse, against_dev=a.against_dev)
    return 0


def cmd_replay(a: argparse.Namespace) -> int:
    from . import store
    from .pipeline import replay
    issues = a.issues or [v.issue for v in store.all_verdicts() if store.read_probe(v.issue)]
    same = 0
    for n in issues:
        old = store.read_verdict(n)
        v = replay(n, log=_log, linux=a.linux)
        same += bool(old and old.verdict == v.verdict)
    print(f"\nreplayed {len(issues)} probes; {same} reproduced their recorded verdict")
    return 0


def cmd_show(a: argparse.Namespace) -> int:
    from . import store
    from .report import comment_markdown
    v, case = store.read_verdict(a.issue), store.read_case(a.issue)
    if not v or not case:
        print(f"no recorded verdict for #{a.issue}; run `tallyman verify {a.issue}` first")
        return 1
    print(comment_markdown(v, case))
    return 0


def cmd_post(a: argparse.Namespace) -> int:
    from .publish import post_with_approval
    return 0 if post_with_approval(a.issue, model=a.model, log=_log) else 1


def cmd_eval_summary(a: argparse.Namespace) -> int:
    from . import store
    from .eval import summarize_recorded
    s = summarize_recorded(a.positive or [], a.negative or [])
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "rows"} for k, v in s.items()}, indent=2))
    return 0


def cmd_eval(a: argparse.Namespace) -> int:
    from . import eval as ev
    pos_ids = a.positive_issues or ev.positive_set(limit=a.positive)
    neg_ids = a.negative_issues or (ev.negative_set() if a.negative else [])
    _log(f"eval: {len(pos_ids)} positive, {len(neg_ids)} negative")
    pos = ev.run_positive(pos_ids, model=a.model, log=_log) if pos_ids else []
    neg = ev.run_negative(neg_ids, model=a.model, log=_log) if neg_ids else []
    s = ev.summarize(pos, neg)
    print(json.dumps({k: {kk: vv for kk, vv in v.items() if kk != "rows"} for k, v in s.items()}, indent=2))
    return 0


def cmd_regress(a: argparse.Namespace) -> int:
    from .watch import regress
    s = regress(a.version, log=_log, issues=a.issues or None, stored=a.stored)
    print(f"\n{s['checked']} stored probes {'re-checked' if a.stored else 're-run'} on {a.version}; "
          f"{s['regressed']} regressed")
    return 1 if s["regressed"] else 0


def cmd_watch(a: argparse.Namespace) -> int:
    from .watch import watch
    watch(every_seconds=a.every * 60, model=a.model, log=_log, once=a.once)
    return 0


def cmd_review(a: argparse.Namespace) -> int:
    """Record a human review of a verdict (REJECTED verdicts are reviewed before anything is reported upstream)."""
    from . import store
    from datetime import datetime, timezone
    v = store.read_verdict(a.issue)
    if not v:
        print(f"no recorded verdict for #{a.issue}")
        return 1
    outcome = "confirmed" if a.confirm else "inconclusive" if a.inconclusive else "probe-error"
    store.write_json(store.results_dir(a.issue) / "review.json", {
        "issue": a.issue, "verdict": v.verdict, "outcome": outcome, "note": a.confirm or a.inconclusive or a.probe_error,
        "probe_sha256": v.probe_sha256, "reviewed_at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    print(f"#{a.issue}: {v.verdict} reviewed as {outcome}")
    return 0


def cmd_redecide(a: argparse.Namespace) -> int:
    """Apply the current verdict rules to the stored runs (no probe is re-run)."""
    from . import store
    from .models import Verdict
    from .verdict import decide
    changed = 0
    for v in store.all_verdicts():
        case = store.read_case(v.issue)
        if case is None or v.verdict == "NOT_SHIPPED" or v.fix is None:
            continue
        nv = decide(case, v.prev, v.fix, probe_sha256=v.probe_sha256)
        nv.linux_fix, nv.decided_at = v.linux_fix, v.decided_at
        if nv.verdict != v.verdict or nv.reasons != v.reasons:
            changed += nv.verdict != v.verdict
            if nv.verdict != v.verdict:
                print(f"#{v.issue}: {v.verdict} -> {nv.verdict}")
            store.write_json(store.results_dir(v.issue) / "verdict.json", nv)
        replay_path = store.results_dir(v.issue) / "replay.json"
        if replay_path.exists():  # a replay is judged by the same rules as the run it reproduces
            rp = Verdict.model_validate_json(replay_path.read_text(encoding="utf-8"))
            if rp.fix is not None:
                nr = decide(case, rp.prev, rp.fix, probe_sha256=rp.probe_sha256)
                nr.linux_fix, nr.decided_at = rp.linux_fix, rp.decided_at
                if nr.verdict != rp.verdict or nr.reasons != rp.reasons:
                    store.write_json(replay_path, nr)
    print(f"{changed} verdicts changed")
    return 0


def cmd_mcp(a: argparse.Namespace) -> int:
    from .mcp_server import main as serve
    serve()
    return 0


def cmd_init(a: argparse.Namespace) -> int:
    from .config import init
    path = init(a.preset, a.model, a.extra_model or [])
    print(f"openminion config written to {path} (brain: autonomous budget extension, no fact extraction)")
    return 0


def cmd_board(a: argparse.Namespace) -> int:
    from .board import render
    out = render(Path(a.out))
    print(f"board written to {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    _prepare_runtime()
    p = argparse.ArgumentParser(prog="tallyman", description=(
        "Check shipped openminion fixes against the maintainer's acceptance notes on the published wheel, "
        "with the previous release as a negative control."))
    sub = p.add_subparsers(dest="cmd", required=True)

    i = sub.add_parser("init", help="write the openminion config Tallyman runs on")
    i.add_argument("--preset", choices=["venice", "cortensor-portal", "openrouter"], default="venice")
    i.add_argument("--model", default="qwen3-coder-480b-a35b-instruct-turbo")
    i.add_argument("--extra-model", action="append")
    i.set_defaults(fn=cmd_init)

    v = sub.add_parser("verify", help="verify one or more issues end to end")
    v.add_argument("issues", type=int, nargs="+")
    v.add_argument("--model", help="model id from the openminion config (default: the config's default)")
    v.add_argument("--fresh", action="store_true", help="author a new probe even if one is stored")
    v.add_argument("--linux", action="store_true", help="repeat the fixed release under Linux (WSL)")
    v.add_argument("--show", action="store_true", help="print the closure-ready report")
    v.add_argument("--delegate", action="store_true", help="author through a bounded subagent of a parent agent")
    v.add_argument("--against-dev", action="store_true",
                   help="for a merged but unreleased fix: latest published wheel vs the dev branch")
    v.set_defaults(fn=cmd_verify)

    s = sub.add_parser("sweep", help="verify every issue with a label (delegates one bounded subagent per issue)")
    s.add_argument("--label", default="status:awaiting-release")
    s.add_argument("--limit", type=int, default=0)
    s.add_argument("--model")
    s.add_argument("--linux", action="store_true")
    s.add_argument("--shards", type=int, default=None, help="parallel slots (default 3)")
    s.add_argument("--fresh", action="store_true", help="author new probes even where one is stored")
    s.add_argument("--reverse", action="store_true", help="work from the highest issue number down")
    s.add_argument("--against-dev", action="store_true", help="pass --against-dev to every worker")
    s.add_argument("issues", type=int, nargs="*", help="restrict to these issues")
    s.set_defaults(fn=cmd_sweep)

    r = sub.add_parser("replay", help="re-run stored probes on fresh environments (no model, no keys)")
    r.add_argument("issues", type=int, nargs="*")
    r.add_argument("--linux", action="store_true")
    r.set_defaults(fn=cmd_replay)

    sh = sub.add_parser("show", help="print the closure-ready report for a verified issue")
    sh.add_argument("issue", type=int)
    sh.set_defaults(fn=cmd_show)

    po = sub.add_parser("post", help="post the report to the issue (asks for approval first)")
    po.add_argument("issue", type=int)
    po.add_argument("--model")
    po.set_defaults(fn=cmd_post)

    e = sub.add_parser("eval", help="backtest against the maintainer's past acceptance decisions")
    e.add_argument("--positive", type=int, default=10, help="how many closed, published-accepted issues")
    e.add_argument("--positive-issues", type=int, nargs="*")
    e.add_argument("--negative", action="store_true", help="also run merged-but-unreleased issues against dev")
    e.add_argument("--negative-issues", type=int, nargs="*")
    e.add_argument("--model")
    e.set_defaults(fn=cmd_eval)

    rg = sub.add_parser("regress", help="re-run every accepted issue's stored probe on a later release (no model)")
    rg.add_argument("version")
    rg.add_argument("issues", type=int, nargs="*")
    rg.add_argument("--stored", action="store_true", help="re-decide from the runs already recorded for this release")
    rg.set_defaults(fn=cmd_regress)

    w = sub.add_parser("watch", help="poll PyPI; on a new release verify newly shipped fixes and check regressions")
    w.add_argument("--every", type=int, default=30, help="minutes between checks")
    w.add_argument("--once", action="store_true")
    w.add_argument("--model")
    w.set_defaults(fn=cmd_watch)

    rv = sub.add_parser("review", help="record a human review of a verdict")
    rv.add_argument("issue", type=int)
    g = rv.add_mutually_exclusive_group(required=True)
    g.add_argument("--confirm", metavar="NOTE", help="the verdict holds (what was checked by hand)")
    g.add_argument("--probe-error", metavar="NOTE", help="the probe, not the release, caused the verdict")
    g.add_argument("--inconclusive", metavar="NOTE", help="neither the release nor the probe can be blamed from this run")
    rv.set_defaults(fn=cmd_review)

    rd = sub.add_parser("redecide", help="apply the current verdict rules to stored runs (no re-run)")
    rd.set_defaults(fn=cmd_redecide)

    m = sub.add_parser("mcp", help="serve recorded verdicts over MCP stdio (read-only)")
    m.set_defaults(fn=cmd_mcp)

    es = sub.add_parser("eval-summary", help="summarize recorded backtest verdicts (no runs)")
    es.add_argument("--positive", type=int, nargs="*")
    es.add_argument("--negative", type=int, nargs="*")
    es.set_defaults(fn=cmd_eval_summary)

    b = sub.add_parser("board", help="render the static release board from results/")
    b.add_argument("--out", default="site")
    b.set_defaults(fn=cmd_board)

    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())

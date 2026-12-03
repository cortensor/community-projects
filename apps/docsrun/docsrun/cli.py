"""docsrun CLI: extract, run as written, investigate failures, write numbers."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from .extract import Item, extract_tree
from .sandbox import ModelEndpoint


def _load_items(path: Path) -> list[Item]:
    return [Item(**d) for d in json.loads(path.read_text())]


def cmd_extract(a) -> int:
    items = extract_tree(Path(a.corpus))
    Path(a.out).write_text(json.dumps([i.to_dict() for i in items], indent=1))
    print(f"{len(items)} items -> {a.out}")
    return 0


def cmd_baseline(a) -> int:
    from .baseline import run_pages

    items = _load_items(Path(a.items))
    if a.only:
        items = [i for i in items if a.only in i.page]
    ep = ModelEndpoint.from_env()
    out = Path(a.out)
    results: dict = {}
    t0 = time.time()

    def on(it: Item, res: dict) -> None:  # called under the runner's lock
        results[it.id] = res
        mark = "ok " if res["ok"] else ("TO " if res["timed_out"] else "ERR")
        print(f"{mark} {res['seconds']:6.1f}s {it.page}:{it.line} {it.code[:90]!r}", flush=True)
        out.write_text(json.dumps({"model": ep.label if ep else None, "started": t0, "results": results}, indent=1))

    run_pages(Path(a.corpus), Path(a.venv_bin), items, ep, on)
    ok = sum(1 for r in results.values() if r["ok"])
    print(f"{ok}/{len(results)} ran as written in {time.time() - t0:.0f}s")
    return 0


def cmd_review(a) -> int:
    from .review import review

    items = _load_items(Path(a.items))
    if a.only:
        keep = set(a.only.split(","))
        items = [i for i in items if i.id in keep or i.page in keep]
    sandbox_ep = ModelEndpoint.from_env()
    agent_ep = ModelEndpoint.from_env("DOCSRUN_AGENT_") or sandbox_ep
    out = Path(a.out)
    records: list[dict] = []
    t0 = time.time()
    from .publish import _git
    here = Path(__file__).parent
    commit = _git("rev-parse", "--short", "HEAD", cwd=here) + ("-dirty" if _git("status", "--porcelain", "docsrun", cwd=here.parent) else "")

    def emit(ev: dict) -> None:
        if ev["type"] == "item":
            records.append(ev)
            v = ev.get("verdict") or {}
            fix = (ev.get("agent") or {}).get("fix_check") or {}
            print(f"{'ok ' if ev['run']['ok'] else 'ERR'} {ev['page']}:{ev['line']} {ev['code'][:60]!r} "
                  f"-> {v.get('category', '')} {v.get('by', '')} {'FIX-OK' if fix.get('ok') and fix.get('runs_example') else ''}{' revised' if (ev.get('agent') or {}).get('first_verdict') else ''}", flush=True)
            out.write_text(json.dumps({"sandbox_model": sandbox_ep.label if sandbox_ep else None,
                                       "agent_model": agent_ep.label, "docsrun_commit": commit, "started": t0, "records": records}, indent=1))

    extra = review(Path(a.corpus), Path(a.venv_bin), items, sandbox_ep, agent_ep, Path(a.agent_home), emit,
                   with_oneshot=not a.no_oneshot, use_agent=not a.no_agent, rpm=a.rpm)
    out.write_text(json.dumps({"sandbox_model": sandbox_ep.label if sandbox_ep else None, "agent_model": agent_ep.label,
                               "docsrun_commit": commit, "started": t0, "finished": time.time(), "records": records, **extra}, indent=1))
    print(f"{len(records)} items in {time.time() - t0:.0f}s -> {out}")
    return 0


def cmd_publish(a) -> int:
    from .publish import publish

    from .publish import render_readme

    n = publish(Path(a.review), Path(a.baseline) if a.baseline else None, Path(a.out),
                Path(a.labels) if a.labels else None)
    if a.readme:
        render_readme(Path(a.readme), n)
    print(json.dumps(n, indent=1))
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="docsrun")
    sub = p.add_subparsers(dest="cmd", required=True)
    e = sub.add_parser("extract")
    e.add_argument("corpus")
    e.add_argument("--out", default="items.json")
    e.set_defaults(fn=cmd_extract)
    b = sub.add_parser("baseline", help="run every item exactly as written")
    b.add_argument("corpus")
    b.add_argument("--items", default="items.json")
    b.add_argument("--venv-bin", default=str(Path(sys.executable).parent))
    b.add_argument("--only", default="")
    b.add_argument("--out", default="baseline.json")
    b.set_defaults(fn=cmd_baseline)
    r = sub.add_parser("review", help="run as written, then explain every failure and check fixes")
    r.add_argument("corpus")
    r.add_argument("--items", default="items.json")
    r.add_argument("--venv-bin", default=str(Path(sys.executable).parent))
    r.add_argument("--agent-home", default=".docsrun-agent")
    r.add_argument("--only", default="", help="comma-separated item ids or page paths")
    r.add_argument("--no-oneshot", action="store_true")
    r.add_argument("--no-agent", action="store_true")
    r.add_argument("--rpm", type=int, default=25)
    r.add_argument("--out", default="review.json")
    r.set_defaults(fn=cmd_review)
    pb = sub.add_parser("publish", help="write numbers.json, report.json and item records for the site")
    pb.add_argument("review")
    pb.add_argument("--baseline", default="")
    pb.add_argument("--labels", default="")
    pb.add_argument("--out", default="web/data")
    pb.add_argument("--readme", default="", help="rewrite the numbers block in this README")
    pb.set_defaults(fn=cmd_publish)
    a = p.parse_args(argv)
    return a.fn(a)


if __name__ == "__main__":
    raise SystemExit(main())

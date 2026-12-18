"""lexwatch: python -m lexwatch [check|review|baseline] [--model M] [--yes] [--limit N]"""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import check

OUT = Path(__file__).resolve().parent.parent / "out"


def cmd_check(args) -> int:
    findings = check.check_all()
    OUT.mkdir(exist_ok=True)
    (OUT / "last_check.json").write_text(json.dumps(check.as_dicts(findings), ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps(check.summary(findings)))
    return 0


def cmd_baseline(args) -> int:
    print(check.write_baseline(check.check_all()), "articles hashed")
    return 0


REFUSAL = "could not safely update the task conditions"


def cmd_review(args) -> int:
    from .agent import make_agent

    flags = [f for f in check.check_all() if f.status != "ok"]
    seen, todo = set(), []
    for f in flags:
        k = (f.guide_id, f.step_id, f.article)
        if k not in seen:
            seen.add(k); todo.append(f)
    if args.only:
        wanted = set(args.only.split(","))
        todo = [f for f in todo if f.guide_id in wanted or f"{f.guide_id}/{f.step_id}" in wanted]
    todo = todo[: args.limit] if args.limit else todo

    def approve(tool_name, tool_args, approval_id):
        line = f"[approval] {tool_name} {tool_args.get('guide_id')}/{tool_args.get('step_id')} -> {tool_args.get('verdict')}: {tool_args.get('reason_pt')}"
        print(line, flush=True)
        if args.yes:
            return True
        return input("approve? [y/N] ").strip().lower() in {"y", "yes", "s", "sim"}

    log = []
    for i, f in enumerate(todo, 1):
        t0 = time.time()
        for attempt in range(1, args.retries + 2):
            with make_agent(args.model, session_id=f"lexwatch-{int(time.time())}-{i}-{attempt}") as agent:
                msg = f"Review guide_id={f.guide_id} step_id={f.step_id} article={f.article} (flag: {f.status})."
                try:
                    r = agent.run(msg, timeout_seconds=240, approval_callback=approve)
                    md = dict(r.metadata or {})
                    entry = {"flag": f.__dict__, "text": r.text, "elapsed_s": round(time.time() - t0, 1),
                             "llm_calls": md.get("llm_calls_count"), "tool_calls": md.get("tool_calls_count"),
                             "input_tokens": md.get("total_input_tokens_used"), "termination": md.get("tool_loop_termination_reason")}
                except Exception as e:  # keep going; the failure is itself a finding
                    entry = {"flag": f.__dict__, "error": f"{type(e).__name__}: {e}", "elapsed_s": round(time.time() - t0, 1)}
            entry["attempts"] = attempt
            # OpenMinion sometimes refuses before any tool call ("could not safely update the task conditions",
            # upstream #870/#895/#1129). A fresh session usually goes through, so retry instead of losing the flag.
            # metadata counters come back as strings ("0"), so convert before testing
            refused_before_tools = REFUSAL in (entry.get("text") or "") and int(entry.get("tool_calls") or 0) == 0
            if not refused_before_tools and "error" not in entry:
                break
            if "RATE_LIMITED" in entry.get("error", ""):
                break  # retrying a quota block only burns more quota; the next scheduled run picks it up
            time.sleep(args.pace)
        log.append(entry)
        time.sleep(args.pace)
        print(f"{i}/{len(todo)} {f.guide_id}/{f.step_id} art.{f.article} {entry.get('elapsed_s')}s try {entry['attempts']} {entry.get('termination') or entry.get('error','')}", flush=True)
    OUT.mkdir(exist_ok=True)
    (OUT / f"review_{int(time.time())}.json").write_text(json.dumps(log, ensure_ascii=False, indent=1), encoding="utf-8")
    return 0


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="lexwatch")
    p.add_argument("command", choices=["check", "review", "baseline"])
    p.add_argument("--model")
    p.add_argument("--yes", action="store_true", help="approve queue writes without asking")
    p.add_argument("--limit", type=int, default=0)
    p.add_argument("--only", help="comma-separated guide ids or guide/step ids")
    p.add_argument("--retries", type=int, default=2, help="fresh-session retries when the agent refuses before any tool call")
    p.add_argument("--pace", type=float, default=15.0, help="seconds between flags (free-tier rate limits)")
    args = p.parse_args(argv)
    return {"check": cmd_check, "review": cmd_review, "baseline": cmd_baseline}[args.command](args)


if __name__ == "__main__":
    sys.exit(main())

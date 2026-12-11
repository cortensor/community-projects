from __future__ import annotations

import argparse
import json
import sys
import time
from dataclasses import asdict
from pathlib import Path

from . import sources, tools
from .agent import Mintwise, Result
from .flags import evaluate

MAX_MINTS = 5

DISCLAIMER = "For information only. Not financial advice, and not an endorsement of any token."


def _print_result(res: Result) -> None:
    b = res.brief
    print()
    print("=" * 72)
    print(b.headline)
    print("-" * 72)
    print(b.summary)
    print(f"Look at first: {b.look_first}")
    print("=" * 72)
    print("Facts the brief is based on (straight from the data, not from the model):")
    for e in res.ledger.entries:
        print(tools.render(e))
    for n in res.ledger.notes:
        print("NOTE:", n.replace("TOKEN ", "").replace("WALLET ", "").replace("(unlisted address): refused. That address", "an address you did not give was refused; that address"))
    print()
    note = "written by the model and verified against the data" if res.source == "model" else "built from the data, because the model's version failed the check: " + "; ".join(x.rstrip(".") for x in res.problems)
    print(f"Brief {note}. Turns: {res.attempts}. Time: {res.seconds:.0f}s.")
    print(sources.ATTRIBUTION)
    print(DISCLAIMER)


def _save(res: Result, out: Path) -> Path:
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"brief-{int(time.time())}.json"
    path.write_text(json.dumps({
        "brief": res.brief.model_dump(), "source": res.source, "attempts": res.attempts, "problems": res.problems,
        "entries": [asdict(e) for e in res.ledger.entries], "notes": res.ledger.notes, "calls": res.ledger.calls,
        "session_id": res.session_id, "model_texts": res.model_texts, "seconds": round(res.seconds, 1), "stats": res.stats,
    }, indent=2) + "\n")
    (out / "last_session").write_text(res.session_id)
    return path


def _approve(tool_name: str, args: dict, *_: object) -> bool:
    print(f"\nThe agent wants to run {tool_name} with {json.dumps(args)}. This changes a local file.")
    try:
        answer = input("Allow? [y/N] ")
    except EOFError:  # stdin closed: treat as a no
        print("n (no input, treated as no)")
        return False
    return answer.strip().lower() in ("y", "yes")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="mintwise", description="Check a Solana token or wallet for risks, in plain words.")
    p.add_argument("--config", help="OpenMinion config file (or set OPENMINION_CONFIG)")
    p.add_argument("--out", default="var", help="where briefs are saved")
    sub = p.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("token", help="brief on one or more token mint addresses")
    t.add_argument("mints", nargs="+")
    t.add_argument("--ask", help="a follow-up question for the same session")
    w = sub.add_parser("wallet", help="brief on the tokens in a public wallet address (read-only)")
    w.add_argument("address")
    w.add_argument("--ask", help="a follow-up question for the same session")
    a = sub.add_parser("ask", help="follow-up question on the last brief")
    a.add_argument("question")
    wt = sub.add_parser("watch", help="add a token to the local watchlist (asks for your approval first)")
    wt.add_argument("mint")
    f = sub.add_parser("flags", help="no model: print the plain flags for one token")
    f.add_argument("mint")
    args = p.parse_args(argv)

    if args.cmd == "flags":
        try:
            report = sources.token_report(args.mint)
        except sources.SourceError as e:
            print("Could not check that token:", e)
            return 1
        v = evaluate(report)
        print(f"{report.symbol} ({report.name}): {v.headline}")
        for fl in v.flags:
            print(f"  [{fl.level}] {fl.title}: {fl.detail}")
        print(sources.ATTRIBUTION)
        print(DISCLAIMER)
        return 0

    out = Path(args.out)
    # Cheap input checks come first, so a wrong request gets a friendly answer without needing a model or a config file.
    sid = None
    saved_mints: list[str] = []
    if args.cmd == "watch":
        if not sources.is_address(args.mint):
            print("That is not a Solana token address, so nothing was added to the watchlist.")
            return 1
        sid = (out / "last_session").read_text().strip() if (out / "last_session").exists() else None
    elif args.cmd == "ask":
        briefs = sorted(out.glob("brief-*.json"))
        if not (out / "last_session").exists() or not briefs:
            print("There is no saved brief yet. Run 'mintwise token <mint>' first, then ask.")
            return 1
        sid = (out / "last_session").read_text().strip()
        try:
            saved_mints = [e["mint"] for e in json.loads(briefs[-1].read_text())["entries"]]
        except (OSError, ValueError, KeyError, TypeError):
            print("The last saved brief could not be read. Run 'mintwise token <mint>' again, then ask.")
            return 1
    elif args.cmd == "token" and len(args.mints) > MAX_MINTS:
        print(f"Please give at most {MAX_MINTS} token addresses at a time (you gave {len(args.mints)}).")
        return 1

    nothing_checked = False
    mw = Mintwise(args.config)
    try:
        if args.cmd == "watch":
            tools.allow([args.mint])
            print(mw.follow_up(sid, f"Add this token to my watchlist: {args.mint}", _approve, forced=["watch_token"]))
            return 0
        if args.cmd == "ask":
            tools.allow(saved_mints)
            print(mw.follow_up(sid, args.question, _approve))
            return 0
        res = mw.brief(" ".join(args.mints) if args.cmd == "token" else args.address, "token" if args.cmd == "token" else "wallet", log=lambda s: print("..", s, file=sys.stderr))
        _print_result(res)
        print("Saved:", _save(res, out))
        nothing_checked = not res.ledger.entries
        if getattr(args, "ask", None):
            print("\nFollow-up:", args.ask)
            print(mw.follow_up(res.session_id, args.ask, _approve))
    finally:
        mw.close()
    return 1 if args.cmd in ("token", "wallet") and nothing_checked else 0


if __name__ == "__main__":
    raise SystemExit(main())

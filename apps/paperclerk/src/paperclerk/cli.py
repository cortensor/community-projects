"""paperclerk: a local-first paperwork clerk on the OpenMinion 0.1 Python SDK.

    paperclerk init  --workspace work          # copy the sample inbox
    paperclerk run   --workspace work --approve ask
    paperclerk digest --workspace work
"""

from __future__ import annotations

import argparse
import json
import shutil
import sys
import time
import uuid
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .clerk import extract, file_batch
from .ledger import READABLE_SUFFIXES, Ledger, normalize_category, sha256_of
from .quotecheck import check_card

SAMPLES = Path(__file__).resolve().parent / "samples" / "inbox"


def _say(message: str) -> None:
    print(message, flush=True)


def cmd_init(args: argparse.Namespace) -> int:
    workspace = Path(args.workspace)
    inbox = workspace / "inbox"
    inbox.mkdir(parents=True, exist_ok=True)
    copied = 0
    source = SAMPLES.parent / "later" if args.later else SAMPLES
    for sample in sorted(source.iterdir()):
        target = inbox / sample.name
        if not target.exists():
            shutil.copy2(sample, target)
            copied += 1
    _say(f"inbox ready: {inbox} ({copied} sample documents copied)")
    return 0


def _decider(mode: str):
    def decide(tool_name: str, args: dict, approval_id: str) -> bool:
        label = f"{tool_name}({args.get('file_name')} -> {args.get('category')})"
        if mode == "allow":
            _say(f"  approval {approval_id[-6:]}: {label} -> allowed (--approve allow)")
            return True
        if mode == "deny":
            _say(f"  approval {approval_id[-6:]}: {label} -> denied (--approve deny)")
            return False
        answer = input(f"  approve {label}? [y/N] ").strip().lower()
        if not sys.stdin.isatty():
            _say(answer or "n")
        return answer in {"y", "yes"}

    return decide


def cmd_run(args: argparse.Namespace) -> int:
    workspace = Path(args.workspace)
    inbox = workspace / "inbox"
    filed_root = workspace / "filed"
    ledger = Ledger(workspace)
    run_id = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ") + "-" + uuid.uuid4().hex[:6]
    session_id = f"paperclerk-{run_id}"
    run: dict = {"run_id": run_id, "session_id": session_id, "documents": [], "filing": None}
    started = time.perf_counter()

    pending = []
    for path in sorted(inbox.iterdir()) if inbox.exists() else []:
        if path.suffix.lower() not in READABLE_SUFFIXES:
            continue
        digest = sha256_of(path)
        if ledger.known(digest):
            _say(f"skip  {path.name}: already processed (sha256 {digest[:12]})")
            continue
        pending.append((path, digest))
    if args.limit:
        pending = pending[: args.limit]
    _say(f"run {run_id}: {len(pending)} new document(s), session {session_id}")

    batch: dict[str, str] = {}
    for index, (path, digest) in enumerate(pending, start=1):
        _say(f"[{index}/{len(pending)}] reading {path.name} ...")
        outcome = extract(path, ledger, session_id=f"{session_id}-{digest[:8]}",
                          agent_id=args.agent, timeout=args.timeout, mask=not args.no_mask)
        text = outcome.pop("text")
        if outcome.get("masked_tool_words"):
            _say(f"      masked tool-name words before sending: {', '.join(outcome['masked_tool_words'])}")
        record = {"file": path.name, "sha256": digest, "outcome": outcome["result"],
                  "seconds": outcome["seconds"], "session_id": outcome["session_id"],
                  "agent_metadata": outcome.get("agent_metadata", {}),
                  "masked_tool_words": outcome.get("masked_tool_words", [])}
        if outcome["result"] != "ok":
            record.update(status="needs_review", card={}, flags=[f"model turn: {outcome['result']}"],
                          detail=outcome.get("error") or outcome.get("raw_text"))
            _say(f"      needs review: model turn {outcome['result']} ({outcome['seconds']}s)")
        else:
            card = outcome["card"]
            card["category"] = normalize_category(card.get("category"))
            evidence = check_card(card, text)
            if evidence.category and evidence.category != card["category"]:
                _say(f"      rule: {card['category']} -> {evidence.category} ({'; '.join(evidence.notes)})")
                card["category"] = evidence.category
            if not outcome.get("history", "").startswith("No history"):
                _say(f"      ledger: {outcome['history']}")
            card["due_date"], card["amount"], card["quote"] = (
                evidence.due_date, evidence.amount, evidence.quote)
            record.update(status=evidence.status, card=card, flags=evidence.flags,
                          model_claimed={k: outcome["card"].get(k) for k in ("due_date", "amount")},
                          notes=evidence.notes, retried=bool(outcome.get("retried_after")))
            _say(f"      {card['category']:<11} {(card.get('sender') or '-')[:34]:<34} "
                 f"due={card['due_date'] or '-'} amount={card['amount'] or '-'} "
                 f"[{evidence.status}] {outcome['seconds']}s")
            for flag in evidence.flags:
                _say(f"      ! {flag}")
            if evidence.status == "verified" and card["category"] != "suspicious":
                batch[path.name] = card["category"]
        ledger.record_document(digest, record)
        run["documents"].append(record)
        ledger.save()

    if batch and args.approve != "skip":
        _say(f"filing {len(batch)} verified document(s); every move needs approval ...")
        filing = file_batch(batch, inbox, filed_root, session_id=session_id, agent_id=args.agent,
                            timeout=args.timeout, decide=_decider(args.approve))
        for move in filing["moves"]:
            ledger.set_filed(move["file"], move["to"])
            _say(f"      moved {move['file']} -> {move['to']}")
        if filing["still_in_inbox"]:
            _say(f"      left in inbox: {', '.join(filing['still_in_inbox'])}")
        run["filing"] = filing

    run["seconds"] = round(time.perf_counter() - started, 1)
    ledger.add_run(run)
    ledger.save()
    evidence_dir = workspace / ".paperclerk" / "runs"
    evidence_dir.mkdir(parents=True, exist_ok=True)
    (evidence_dir / f"{run_id}.json").write_text(json.dumps(run, indent=2, ensure_ascii=False),
                                                 encoding="utf-8")
    digest_path = write_digest(workspace, ledger)
    _say(f"done in {run['seconds']}s. digest: {digest_path}")
    return 0


def write_digest(workspace: Path, ledger: Ledger) -> Path:
    docs = list(ledger.data["documents"].values())
    todo = [d for d in docs if d["status"] == "verified" and d["card"].get("category") != "suspicious"]
    todo.sort(key=lambda d: (d["card"].get("due_date") or "9999", d["file"]))
    review = [d for d in docs if d["status"] != "verified"]
    suspicious = [d for d in docs if d["card"].get("category") == "suspicious"]
    lines = ["# Paperwork digest", "",
             f"Generated {datetime.now().strftime('%Y-%m-%d %H:%M')} from {len(docs)} document(s).", "",
             "## To do, by deadline", "",
             "| Due | From | Amount | Do this | Evidence | Filed |",
             "| --- | --- | --- | --- | --- | --- |"]
    for d in todo:
        card = d["card"]
        lines.append(f"| {card.get('due_date') or '-'} | {card.get('sender') or '-'} | "
                     f"{card.get('amount') or '-'} | {card.get('action','')} | "
                     f"{(card.get('quote') or '-')[:70]} | {d.get('filed_to') or 'inbox'} |")
    lines += ["", "## Needs a human look", ""]
    for d in review:
        lines.append(f"- **{d['file']}**: " + "; ".join(d.get("flags") or ["unverified"]))
    if not review:
        lines.append("- nothing")
    lines += ["", "## Suspicious", ""]
    for d in suspicious:
        lines.append(f"- **{d['file']}** from {d['card'].get('sender','?')}: do not pay or reply.")
    if not suspicious:
        lines.append("- nothing")
    path = workspace / "digest.md"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def cmd_digest(args: argparse.Namespace) -> int:
    workspace = Path(args.workspace)
    path = write_digest(workspace, Ledger(workspace))
    print(path.read_text(encoding="utf-8"))
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="paperclerk", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--version", action="version", version=f"paperclerk {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    p_init = sub.add_parser("init", help="create a workspace with the sample inbox")
    p_init.add_argument("--workspace", default="work")
    p_init.add_argument("--later", action="store_true",
                        help="drop the next month's sample mail into the inbox")
    p_run = sub.add_parser("run", help="read new inbox documents, verify, file with approval")
    p_run.add_argument("--workspace", default="work")
    p_run.add_argument("--agent", default=None, help="configured OpenMinion agent id")
    p_run.add_argument("--approve", choices=["ask", "allow", "deny", "skip"], default="ask")
    p_run.add_argument("--timeout", type=float, default=600.0, help="seconds per turn")
    p_run.add_argument("--limit", type=int, default=0)
    p_run.add_argument("--no-mask", action="store_true",
                       help="send tool-name words unmasked (reproduces WHAT_WE_LEARNED 0)")
    p_digest = sub.add_parser("digest", help="rebuild and print digest.md")
    p_digest.add_argument("--workspace", default="work")
    args = parser.parse_args(argv)
    handler = {"init": cmd_init, "run": cmd_run, "digest": cmd_digest}[args.command]
    return handler(args)


if __name__ == "__main__":
    sys.exit(main())

#!/usr/bin/env python3
"""Run the TriageDesk demo.

Usage:
    python run_demo.py              # triage all untriaged sample issues
    python run_demo.py --yes        # auto-approve the write tool (hands-off)
    python run_demo.py --recall     # ask the same session what it triaged
    python run_demo.py --digest     # print the current digest, no model call

Environment:
    TRIAGEDESK_ISSUES_DIR   folder of issue .md files (default: sample_issues)
    TRIAGEDESK_STATE_DIR    ledger/digest folder      (default: triage_state)
    TRIAGEDESK_MODEL        model override            (default: config value)
    TRIAGEDESK_TURN_TIMEOUT seconds for the triage turn (default: 1800).
                            On a small CPU-only box a 3B model's tool loop
                            can need far longer — the turn timeout is a
                            budget, not a failure of the workflow.
    TRIAGEDESK_RECALL_TIMEOUT seconds for the recall turn (default: 600)
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.environ.setdefault("OPENMINION_HOME", str(ROOT))
os.environ.setdefault("OPENMINION_DATA_ROOT", str(ROOT / ".openminion"))

from openminion import ProviderError  # noqa: E402

from triagedesk.agent import build_agent  # noqa: E402
from triagedesk.store import Store  # noqa: E402

CONFIG_PATH = str(ROOT / ".openminion" / "agents.json")
SESSION_ID = "triagedesk-main"


def make_store(args: argparse.Namespace) -> Store:
    return Store(issues_dir=Path(args.issues), state_dir=Path(args.state))


def approval_callback(auto_yes: bool):
    """OpenMinion asks here before running the write tool `record_triage`."""

    def _callback(action: str, payload: dict, reason: str) -> bool:
        print(f"\n[approval] action={action} reason={reason}")
        print(f"[approval] payload={payload}")
        if auto_yes:
            print("[approval] auto-approved (--yes)")
            return True
        answer = input("[approval] approve this write? [y/N] ").strip().lower()
        return answer in {"y", "yes"}

    return _callback


def main() -> int:
    parser = argparse.ArgumentParser(description="TriageDesk demo runner")
    parser.add_argument("--issues", default=str(ROOT / "sample_issues"))
    parser.add_argument("--state", default=str(ROOT / "triage_state"))
    parser.add_argument("--model", default=os.environ.get("TRIAGEDESK_MODEL"))
    parser.add_argument("--yes", action="store_true", help="auto-approve writes")
    parser.add_argument("--limit", type=int, default=0,
                        help="triage at most N issues this turn (0 = all). "
                             "On slow CPU-only hardware, batching turns keeps "
                             "each turn inside its time budget; the durable "
                             "session and ledger carry progress between turns.")
    parser.add_argument("--recall", action="store_true",
                        help="ask the existing session what it triaged earlier")
    parser.add_argument("--digest", action="store_true",
                        help="print the digest from the ledger and exit")
    args = parser.parse_args()

    os.environ["TRIAGEDESK_ISSUES_DIR"] = args.issues
    os.environ["TRIAGEDESK_STATE_DIR"] = args.state
    store = make_store(args)

    if args.digest:
        print(store.render_digest())
        return 0

    if not Path(CONFIG_PATH).exists():
        print("Missing OpenMinion config. Run ./setup.sh first.", file=sys.stderr)
        return 2

    agent = build_agent(
        config_path=CONFIG_PATH, model=args.model, session_id=SESSION_ID
    )
    callback = approval_callback(args.yes)

    try:
        with agent:
            if args.recall:
                result = agent.run(
                    "In our earlier work in this session, which issues did you "
                    "triage, and which single one had the highest priority? "
                    "Answer from what you remember of this session.",
                    approval_callback=callback,
                    timeout_seconds=int(
                        os.environ.get("TRIAGEDESK_RECALL_TIMEOUT", "600")
                    ),
                )
            else:
                if args.limit:
                    message = (
                        f"Triage time. Work through the next {args.limit} "
                        "untriaged issue(s) now, following your workflow "
                        "exactly, then stop and summarize."
                    )
                else:
                    message = (
                        "Triage time. Work through every untriaged issue now, "
                        "following your workflow exactly."
                    )
                result = agent.run(
                    message,
                    approval_callback=callback,
                    timeout_seconds=int(
                        os.environ.get("TRIAGEDESK_TURN_TIMEOUT", "1800")
                    ),
                )
    except ProviderError as exc:
        print(f"Provider error: {exc}", file=sys.stderr)
        return 1

    print("\n=== Agent reply ===")
    print(result.text)
    print(f"\n(session: {result.session_id}, run: {result.run_id})")

    digest = store.render_digest()
    digest_path = Path(args.state) / "digest.md"
    digest_path.parent.mkdir(parents=True, exist_ok=True)
    digest_path.write_text(digest, encoding="utf-8")
    print(f"\n=== Digest written to {digest_path} ===")
    print(digest)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

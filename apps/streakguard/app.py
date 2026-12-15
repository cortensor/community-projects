#!/usr/bin/env python3
"""StreakGuard CLI.

Examples:
  python app.py --offline                 # deterministic report, no model
  python app.py                           # OpenMinion agent run
  python app.py --save out/report.md --approve yes
"""
from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))

from streakguard.core import analyze_all, load_checkins, load_configs


def main() -> int:
    parser = argparse.ArgumentParser(description="StreakGuard")
    parser.add_argument("--config", default="examples/projects.json")
    parser.add_argument("--log", default="examples/checkins.csv")
    parser.add_argument("--now", default=None,
                        help="ISO timestamp to audit as 'now' (demo/testing)")
    parser.add_argument("--offline", action="store_true",
                        help="deterministic report only, no model call")
    parser.add_argument("--openminion-config", default=None,
                        help="path to agents.json (default: OpenMinion home)")
    parser.add_argument("--model", default=None,
                        help="provider:model override, e.g. ollama:qwen2.5:1.5b")
    parser.add_argument("--session", default="streakguard-demo")
    parser.add_argument("--save", default=None,
                        help="ask the agent to save a markdown report here")
    parser.add_argument("--timeout", type=float, default=300)
    parser.add_argument("--approve", choices=["yes", "no"], default=None,
                        help="answer for the approval-gated save tool")
    args = parser.parse_args()

    if args.offline:
        now = None
        if args.now:
            now = datetime.fromisoformat(args.now.replace("Z", "+00:00"))
            if now.tzinfo is None:
                now = now.replace(tzinfo=timezone.utc)
        report = analyze_all(load_configs(args.config),
                             load_checkins(args.log), now)
        print(json.dumps(report, indent=2))
        return 0

    from streakguard.agent import run_agent

    outcome = run_agent(
        args.config,
        args.log,
        config_file=args.openminion_config,
        model=args.model,
        session_id=args.session,
        save_to=args.save,
        approve=(args.approve == "yes") if args.approve else None,
        now_iso=args.now,
        timeout_seconds=args.timeout,
    )
    if not outcome["ok"]:
        print(outcome["error"], file=sys.stderr)
        return 1
    print(outcome["text"])
    print(f"\nsession={outcome['session_id']}")
    if outcome["approvals"]:
        print(f"approvals={json.dumps(outcome['approvals'])}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

#!/usr/bin/env python3
"""Run the opsbrief agent on one alert and print the briefing.

    python agent/run_brief.py --alert A-1042

The output is deterministic for a given cassette, which is the point: run it under
`cassette record` once, then under `cassette replay` forever, in CI, with no model.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

from opsbrief import Briefing, build_agent, render


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--alert", default="A-1042")
    parser.add_argument("--prompt", default=None, help="override the request text")
    args = parser.parse_args()

    alert = None
    alerts_path = Path(__file__).resolve().parent.parent / "demos/incident/alerts.json"
    for candidate in json.loads(alerts_path.read_text(encoding="utf-8")):
        if candidate["id"] == args.alert:
            alert = candidate

    prompt = args.prompt or (
        f"Triage alert {args.alert} for service {alert['service'] if alert else 'unknown'}. "
        "Read the alert and the logs, then brief me."
    )

    def approval(action: str, payload: dict, reason: str) -> bool:
        print(f"  ? approval: {action} {json.dumps(payload, ensure_ascii=False)}")
        print("  ? decision: approved (auto, demo harness)")
        return True

    turn_timeout = float(os.environ.get("TURN_TIMEOUT", "600"))
    with build_agent() as agent:
        result = agent.run(prompt, approval_callback=approval, timeout_seconds=turn_timeout)

    briefing: Briefing = result.output
    print()
    print(render(briefing, alert))
    print()
    print("status: briefing complete")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

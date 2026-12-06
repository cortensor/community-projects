#!/usr/bin/env python3
"""Ask the triage session what it remembers - a session-continuity probe.

Run after a triage run with the same --session value. The answer must contain
the issue number the earlier turn marked as top priority, because no other
state is given to this turn.

    OPENMINION_BASE_CONFIG=~/.openminion/agents.json \
      python scripts/check_session.py minion-triage-demo
"""

from __future__ import annotations

import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from minion_triage import gateway_pacing  # noqa: E402
from minion_triage.cli import _agent_config  # noqa: E402
from openminion import Agent, ProviderError, TurnTimeoutError  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("session", nargs="?", default="minion-triage-demo")
    parser.add_argument("--config", default=os.environ.get("OPENMINION_CONFIG"))
    parser.add_argument("--paced", action="store_true", help="Use the local pacing proxy")
    parser.add_argument("--port", type=int, default=8097)
    parser.add_argument("--source-config", default=os.environ.get("OPENMINION_BASE_CONFIG", ""))
    args = parser.parse_args()

    config_path = args.config or _agent_config(argparse.Namespace(config=None))
    server = None
    if args.paced:
        from scripts.run_live import make_config  # type: ignore

        if not args.source_config:
            parser.error("--paced needs --source-config")
        config_path = str(make_config(Path(args.source_config), ROOT / "state" / "paced-agents.json", args.port))
        server, _ = gateway_pacing.start(port=args.port, log_path=ROOT / "runs" / "session-probe.jsonl")
    try:
        with Agent(
            config_path=config_path,
            agent_id="openminion",
            instructions="Answer from what happened earlier in this session. Be brief.",
            tools=[],
            session_id=args.session,
        ) as agent:
            result = agent.run(
                "Which issue did you mark as the top priority in this session, and what severity "
                "did you give it? One sentence, no tools.",
                timeout_seconds=240,
            )
    except (ProviderError, TurnTimeoutError) as exc:
        print(f"provider failed: {exc}", file=sys.stderr)
        return 2
    finally:
        if server is not None:
            server.shutdown()
    print(result.text)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

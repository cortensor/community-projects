"""CLI entry point for Cortensor Minion Guard."""

from __future__ import annotations

import argparse
import sys

from openminion import AgentOutputValidationError, ProviderError, TurnTimeoutError

from .agent import run_preflight


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="cortensor-guard",
        description="Run an autonomous repo + inference node pre-flight check via OpenMinion 0.1.",
    )
    parser.add_argument(
        "--repo",
        default=".",
        help="Path to the local git repository to inspect (default: .)",
    )
    parser.add_argument(
        "--endpoint",
        default="http://127.0.0.1:11434/api/tags",
        help="Inference / Cortensor node HTTP endpoint to probe",
    )
    parser.add_argument(
        "--agent",
        default=None,
        help="Configured OpenMinion agent id (default: configured default agent)",
    )
    parser.add_argument(
        "--config",
        default=None,
        help="Optional explicit OpenMinion agents.json / config path",
    )
    parser.add_argument(
        "--save-report",
        action="store_true",
        help="Allow the guarded write_preflight_report tool via approval_callback",
    )
    parser.add_argument(
        "--stream",
        action="store_true",
        help="Stream progress deltas during the run",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=240.0,
        help="Turn timeout in seconds (default: 240)",
    )
    args = parser.parse_args(argv)

    def _on_delta(event: object) -> None:
        text = getattr(event, "text", None) or getattr(event, "delta", None)
        if isinstance(text, str) and text:
            sys.stderr.write(text)
            sys.stderr.flush()

    try:
        result = run_preflight(
            repo_path=args.repo,
            endpoint_url=args.endpoint,
            agent_id=args.agent,
            config_path=args.config,
            save_report=args.save_report,
            timeout_seconds=args.timeout,
            on_delta=_on_delta if args.stream else None,
        )
    except TurnTimeoutError as exc:
        print(f"turn timed out: {exc}", file=sys.stderr)
        return 3
    except AgentOutputValidationError as exc:
        print(f"output validation failed: {exc}", file=sys.stderr)
        print(f"raw_text={exc.raw_text}", file=sys.stderr)
        return 2
    except ProviderError as exc:
        print(f"provider failed ({exc.code}): {exc.message}", file=sys.stderr)
        return 1

    print(result.output.model_dump_json(indent=2))
    print(f"session_id={result.session_id} run_id={result.run_id}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

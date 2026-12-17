"""BriefForge command line: research one topic into a sourced brief.

Usage:
    python run_brief.py "How do local-first agent frameworks handle memory?"
    python run_brief.py "Cortensor OpenMinion 0.1" --approve-all

Exit codes: 0 = brief produced, 1 = agent run failed, 2 = no brief produced.
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from openminion import AgentOutputValidationError

from . import agent as agent_module
from .serialize import brief_markdown_to_model


def _newest_brief(briefs_dir: str) -> Path | None:
    """Most recently modified finalized brief, if any."""
    folder = Path(briefs_dir)
    if not folder.exists():
        return None
    files = sorted(folder.glob("*.md"), key=lambda p: p.stat().st_mtime)
    return files[-1] if files else None


def _fallback_brief(briefs_dir: str, topic: str):
    """Serialize the finalized markdown brief into the typed model.

    Used when the model answers its final turn in markdown instead of
    JSON: the research and citations are the agent's own finalized work,
    so this only changes the representation, never the content.
    """
    path = _newest_brief(briefs_dir)
    if path is None:
        return None
    try:
        return brief_markdown_to_model(path.read_text(encoding="utf-8"), topic)
    except Exception as exc:  # noqa: BLE001 - fallback must not crash the CLI
        print(f"fallback serialization failed: {exc}", file=sys.stderr)
        return None


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="run_brief.py",
        description="Research one topic into a sourced brief with BriefForge.",
    )
    parser.add_argument("topic", help="Topic or question to research.")
    parser.add_argument(
        "--approve-all",
        action="store_true",
        help="Auto-approve every tool confirmation (verification runs).",
    )
    parser.add_argument(
        "--model",
        default=agent_module.DEFAULT_MODEL,
        help=f"Model id (default: {agent_module.DEFAULT_MODEL}).",
    )
    parser.add_argument(
        "--config",
        default=str(agent_module.DEFAULT_CONFIG),
        help="OpenMinion config path (default: agents.json).",
    )
    parser.add_argument(
        "--data-dir",
        default=str(agent_module.DEFAULT_DATA_DIR),
        help="Directory for the note memory store.",
    )
    parser.add_argument(
        "--briefs-dir",
        default=str(agent_module.DEFAULT_BRIEFS_DIR),
        help="Directory where finalized briefs are written.",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=600,
        help="Per-run timeout in seconds (default: 600).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.approve_all:
        import os

        os.environ["BRIEFFORGE_AUTO_APPROVE"] = "1"
    agent_module.configure(data_dir=args.data_dir, briefs_dir=args.briefs_dir)
    agent = agent_module.build_agent(
        config_path=args.config,
        model=args.model,
    )
    result = None
    try:
        result = agent.run(
            f"Research this topic and produce a sourced brief: {args.topic}",
            timeout_seconds=args.timeout,
            approval_callback=agent_module.approval_callback,
        )
    except AgentOutputValidationError:
        # The model did the research but answered in markdown instead of
        # the typed JSON. One short repair turn in the same session.
        print(
            "output was not valid JSON; asking for a JSON-only repeat",
            file=sys.stderr,
        )
        try:
            result = agent.run(
                "Reply again with ONLY the JSON object for the brief you "
                "just finalized. Start your reply with { and end with }. "
                "No markdown, no extra text.",
                timeout_seconds=args.timeout,
                approval_callback=agent_module.approval_callback,
            )
        except AgentOutputValidationError:
            print(
                "repair turn also failed; serializing the finalized brief",
                file=sys.stderr,
            )
            output = _fallback_brief(args.briefs_dir, args.topic)
            if output is None:
                return 1
            print(output.model_dump_json(indent=2, ensure_ascii=False))
            return 0
        except Exception as exc:
            print(f"repair run failed: {exc}", file=sys.stderr)
            return 1
    except Exception as exc:  # agent run failed (provider, timeout, ...)
        print(f"agent run failed: {exc}", file=sys.stderr)
        return 1
    finally:
        agent.close()

    print(f"--- run stats: {json.dumps(result.stats, default=str)} ---", file=sys.stderr)
    output = result.output
    if output is None:
        print("no brief produced (empty output)", file=sys.stderr)
        print("raw text:", result.text, file=sys.stderr)
        return 2
    print(output.model_dump_json(indent=2, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())

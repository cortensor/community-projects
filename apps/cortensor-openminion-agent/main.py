#!/usr/bin/env python3
"""CLI: research one topic and write a cited brief (Markdown + JSON).

Usage:
    python main.py "Perkembangan Solana meme coin 2026"
    python main.py "Topik lain" --out output
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from brief_agent import run_brief  # noqa: E402
from openminion import ProviderError  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Create one cited research brief with OpenMinion."
    )
    parser.add_argument("topic", help="Topic to research.")
    parser.add_argument(
        "--config",
        default=str(Path(__file__).resolve().parent / "agents.json"),
        help="OpenMinion config file (default: agents.json).",
    )
    parser.add_argument(
        "--out", default="output", help="Output directory (default: output)."
    )
    args = parser.parse_args()

    try:
        result = run_brief(args.topic, config_path=args.config, output_dir=args.out)
    except ProviderError as exc:
        print(f"provider failed: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001 - surface any run failure plainly
        print(f"run failed: {exc}", file=sys.stderr)
        return 1

    brief = result["brief"]
    print(f"Title: {brief.title}")
    print(f"Sources: {len(brief.citations)}")
    print(f"Markdown: {result['markdown_path']}")
    print(f"JSON: {result['json_path']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

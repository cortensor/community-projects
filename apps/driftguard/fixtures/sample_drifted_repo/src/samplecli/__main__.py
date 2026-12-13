"""Sample CLI fixture with explicit required flags for DriftGuard testing."""

from __future__ import annotations

import argparse
import sys


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="samplecli", description="Sample CLI target")
    sub = parser.add_subparsers(dest="command", required=True)

    inspect_cmd = sub.add_parser("inspect", help="Inspect one repository")
    inspect_cmd.add_argument("--name", required=True, help="Target project name (required)")
    inspect_cmd.add_argument("--format", choices=("text", "json"), default="text", help="Output format")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    print(f"inspected {args.name} as {args.format}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))

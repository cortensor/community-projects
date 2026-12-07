"""Sample release service CLI (v0.2.0 — --dry-run intentionally removed)."""

from __future__ import annotations

import argparse


def build_cli() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="sample-service")
    parser.add_argument("--format", choices=["json", "text"], default="json")
    parser.add_argument("--output", default="manifest.json")
    return parser

#!/usr/bin/env bash
# One working example: brief a topic (default: Large language model).
set -euo pipefail
cd "$(dirname "$0")"
TOPIC="${1:-Large language model}"
python3 briefsmith.py "$TOPIC" --out brief.md
echo "--- facts.json (evidence) ---"
cat facts.json

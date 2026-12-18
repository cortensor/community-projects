#!/usr/bin/env bash
# One working example: QC the 5 sample images in demo-input/.
set -euo pipefail
cd "$(dirname "$0")"
if [ ! -x .venv/bin/python ]; then
  python3.12 -m venv .venv
  .venv/bin/python -m pip install -r requirements.txt
fi
: "${OPENROUTER_API_KEY:?Set OPENROUTER_API_KEY first (a free OpenRouter key works)}"
exec .venv/bin/python run_demo.py "$@"

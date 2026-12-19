#!/usr/bin/env bash
# Guardian Minion — one-command demo (echo provider, no key needed).
set -euo pipefail
cd "$(dirname "$0")"

# Reuse the hackathon workspace venv when present, else a local one.
VENV=.venv
if [ -d ../.venv ]; then VENV=../.venv; fi
if [ ! -d "$VENV" ]; then
  python3 -m venv .venv
  VENV=.venv
fi
"$VENV/bin/python" -m pip install -q -r requirements.txt

if [ ! -f .openminion/agents.json ]; then
  cp .openminion/agents.json.example .openminion/agents.json
fi

PYTHONPATH=src "$VENV/bin/python" -m guardian_minion --provider echo --auto-approve "$@"

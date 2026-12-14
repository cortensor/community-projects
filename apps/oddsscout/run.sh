#!/usr/bin/env bash
# OddsScout one-run demo. Deterministic mode needs no model;
# pass --with-model for the full OpenMinion agent run
# (requires: openminion setup --provider ollama --model qwen2.5:1.5b).
set -euo pipefail
cd "$(dirname "$0")"
export NO_PROXY=localhost,127.0.0.1
if [ -x .venv/bin/python ]; then PY=.venv/bin/python; else PY=python3; fi
exec "$PY" scripts/demo.py "$@"

#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
echo "Configure a model once: .venv/bin/openminion setup --no-chat"
.venv/bin/python agent.py examples/sample_shift_log.csv --yes

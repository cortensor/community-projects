#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
[ -d .venv ] || python3 -m venv .venv
.venv/bin/pip install -q -r requirements.txt
export OPENMINION_HOME="$PWD" OPENMINION_DATA_ROOT="$PWD/.openminion"
[ -f .openminion/agents.json ] || .venv/bin/openminion config init --provider echo
.venv/bin/python deadline_sentinel.py --input examples/opportunities.json

#!/usr/bin/env bash
# One working example. Needs a provider configured first (see README).
set -euo pipefail
cd "$(dirname "$0")"
PY="${PYTHON:-python3}"
[ -x .venv/bin/python ] && PY=.venv/bin/python
"$PY" app.py --followup \
  --title "Agent crashes on startup after upgrade" \
  --body "Since upgrading the agent crashes on startup with a config error and does not work at all. It worked yesterday. Please fix urgently."

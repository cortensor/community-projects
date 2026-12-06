#!/usr/bin/env bash
# Live run against the free OpenAI-compatible gateway (no API key required).
# Usage: scripts/live_run.sh <reports-root> [extra minion-triage args...]
set -euo pipefail
ROOT="${1:-$(cd "$(dirname "$0")/.." && pwd)}"
shift || true
PROFILE="${OPENMINION_HOME:-$HOME/.openminion}"
export OPENMINION_LOG_LEVEL="${OPENMINION_LOG_LEVEL:-ERROR}"
: "${OPENAI_COMPATIBLE_API_KEY:=sk-openminion-demo}"
export OPENAI_COMPATIBLE_API_KEY
exec python3 -m minion_triage --root "$ROOT" --config "${OPENMINION_CONFIG:-$PROFILE/agents.json}" "$@"

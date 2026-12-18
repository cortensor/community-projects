#!/usr/bin/env bash
# One-click example: run the Research Brief Agent against the checked-in
# Ollama profile (config/ollama.json, qwen2.5:3b-instruct).
#
# Prerequisites (see README): venv installed, Ollama serving on 127.0.0.1:11434
# with qwen2.5:3b-instruct pulled.
# Usage: ./run.sh [question] [extra research-brief args...]
# With no question, runs the documented demo question. Type y after the
# preview to save the brief, or press Enter to discard it.
set -uo pipefail
cd "$(dirname "$0")"

export OPENMINION_HOME="${OPENMINION_HOME:-$PWD/.openminion-home}"

QUESTION="${1:-What does READ_ONLY declare in the OpenMinion Python SDK lookup_order example? Paraphrase the evidence.}"
if [ $# -gt 0 ]; then shift; fi

if [ -x .venv/bin/research-brief ]; then
  exec .venv/bin/research-brief "$QUESTION" \
    --url https://raw.githubusercontent.com/openminion/openminion/v0.1.24/examples/sdk/tool_agent.py \
    --note examples/scope-notes.md \
    --config config/ollama.json \
    --model qwen2.5:3b-instruct \
    "$@"
fi

echo "research-brief not found in .venv — run the README setup first:" >&2
echo "  python3.11 -m venv .venv && source .venv/bin/activate && python -m pip install -r requirements.txt" >&2
exit 1

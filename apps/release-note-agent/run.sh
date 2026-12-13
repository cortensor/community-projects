#!/usr/bin/env bash
# Run the release-note agent against a repo.
#
# Provider: OpenRouter when OPENROUTER_API_KEY is set, otherwise local Ollama.
# Usage: ./run.sh [repo-path] [agent args...]
set -uo pipefail
cd "$(dirname "$0")"

PY="${PY:-.venv/bin/python}"
[ -x "$PY" ] || PY=python3

if [ -n "${OPENROUTER_API_KEY:-}" ]; then
  echo "provider: OpenRouter"
  exec "$PY" agents/release_note_agent.py "${1:-.}" "${@:2}"
fi

echo "provider: local Ollama"
export OLLAMA_MODELS="${OLLAMA_MODELS:-$HOME/.ollama/models}"
export OLLAMA_HOST="${OLLAMA_HOST:-127.0.0.1:11434}"
export OLLAMA_CONTEXT_LENGTH="${OLLAMA_CONTEXT_LENGTH:-4096}"
export OPENMINION_HOME="${OPENMINION_HOME:-$PWD/.openminion}"

ollama serve > /tmp/ollama-serve.log 2>&1 &
SERVER=$!
trap 'kill $SERVER 2>/dev/null' EXIT
for _ in $(seq 1 30); do curl -s -m 2 http://127.0.0.1:11434/api/tags >/dev/null && break; sleep 1; done

"$PY" agents/release_note_agent.py "${1:-.}" "${@:2}"

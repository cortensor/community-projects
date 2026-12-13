#!/usr/bin/env bash
# TriageDesk setup: venv + OpenMinion + a local Ollama-backed config.
set -euo pipefail
cd "$(dirname "$0")"

PYTHON="${PYTHON:-python3}"

if [ ! -d .venv ]; then
  "$PYTHON" -m venv .venv
fi
# uv is dramatically faster than pip for OpenMinion's dependency tree;
# fall back to pip when uv is unavailable.
if [ ! -x .venv/bin/uv ]; then
  .venv/bin/pip install --quiet uv || true
fi
if [ -x .venv/bin/uv ]; then
  VIRTUAL_ENV="$PWD/.venv" .venv/bin/uv pip install "openminion==0.1.25" pytest
else
  .venv/bin/pip install "openminion==0.1.25" pytest
fi

export OPENMINION_HOME="$PWD"
export OPENMINION_DATA_ROOT="$PWD/.openminion"

if [ ! -f .openminion/agents.json ]; then
  .venv/bin/openminion config init --provider ollama
fi

# Point the ollama provider at a small, tool-capable local model and give
# CPU inference more time than the 60s default.
.venv/bin/python - << 'PY'
import json
from pathlib import Path

path = Path(".openminion/agents.json")
cfg = json.loads(path.read_text())
ollama = cfg["providers"]["ollama"]
ollama["model"] = "qwen2.5:3b"
ollama["timeout_seconds"] = 240
path.write_text(json.dumps(cfg, indent=2))
print("ollama provider -> model=qwen2.5:3b, timeout_seconds=240")
PY

cat << 'EOF'

Setup complete. Next steps:
  1. Install Ollama (https://ollama.com/download) and pull the model:
       ollama pull qwen2.5:3b
     (Ollama serves on http://127.0.0.1:11434; no API key needed.)
  2. Run the tests:        .venv/bin/python -m pytest -q
  3. Run the demo:         .venv/bin/python run_demo.py --yes
     (drop --yes to approve each write yourself)
EOF

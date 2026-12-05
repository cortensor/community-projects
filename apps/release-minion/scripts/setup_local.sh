#!/usr/bin/env bash
# Configure OpenMinion for a local Ollama model, in a project-local OPENMINION_HOME.
# Prereq: Ollama running on 127.0.0.1:11434 with the model pulled (`ollama pull qwen2.5:7b`).
set -euo pipefail
cd "$(dirname "$0")/.."
export OPENMINION_HOME="$PWD" OPENMINION_DATA_ROOT="$PWD/.openminion"
MODEL=${1:-qwen2.5:7b}
openminion setup --provider ollama --model "$MODEL" --no-chat
python - "$MODEL" <<'PY'
import json, sys
p = ".openminion/agents.json"
c = json.load(open(p))
c["providers"]["ollama"]["model"] = sys.argv[1]
c["providers"]["ollama"]["timeout_seconds"] = 300        # default 60s is too short for CPU inference
c["runtime"]["brain_turn_timeout_seconds"] = 900
c.setdefault("brain", {})["auto_fact_extraction"] = {"enabled": False}  # one fewer model call per turn
json.dump(c, open(p, "w"), indent=2)
print("patched", p)
PY
echo "export OPENMINION_HOME=$PWD OPENMINION_DATA_ROOT=$PWD/.openminion"

#!/usr/bin/env bash
# One-time setup: OpenMinion pointed at a small local model served by Ollama. No API key needed.
#   ollama pull qwen2.5:3b        (a small model that supports tool calls)
set -euo pipefail
export OPENMINION_HOME="${OPENMINION_HOME:-$PWD/openminion-home}"
openminion config init --provider ollama
openminion setup --no-chat --provider ollama --model "${MINTWISE_MODEL:-qwen2.5:3b}"
# The default Ollama request timeout is 60 s. A 3B model on a CPU needs longer for a tool turn.
python3 - <<'PY'
import json, os
p = os.path.join(os.environ["OPENMINION_HOME"], ".openminion", "agents.json")
d = json.load(open(p))
d["providers"]["ollama"]["timeout_seconds"] = 600
json.dump(d, open(p, "w"), indent=2)
PY
echo "Config written to $OPENMINION_HOME/.openminion/agents.json"
echo "Use it with:  mintwise --config $OPENMINION_HOME/.openminion/agents.json token <mint>"

#!/usr/bin/env bash
# BriefRadar local setup: configure OpenMinion for a CPU-only Ollama model.
#
# Why this script exists — measured on a shared 1.5-vCPU VM with a local
# 1.5B model behind Ollama:
#  * The stock provider timeout (60s per request) and turn timeouts (90s)
#    kill every local-model turn long before the model answers. The ONLY
#    config change that proved safe is raising all four timeouts below.
#  * We also tried "trimming" the runtime (memory off, validate plugin
#    off, native tool_call_strategy, complex-request planning off,
#    single-process mode). DO NOT DO THAT: with those changes the brain
#    loop's entry task-context step rejected every turn ("I could not
#    safely update the task conditions", tool_calls=0) and turn 2 fell
#    back to a hallucinated answer. The stock pipeline — fallback tool
#    strategy, memory on, validate plugin on, daemon mode — with the
#    1.5B model is the combination that actually executes tools.
#    Full evidence: docs/WHAT_WE_LEARNED.md.
#
# Also note: if your shell exports a NO_PROXY list containing bracketed
# IPv6 entries (common in sandboxed CI VMs), httpx (trust_env=True) fails
# with "InvalidURL: Invalid port: ':1]'" before any request is sent.
# Export a clean NO_PROXY for the run, as done below.
set -euo pipefail
cd "$(dirname "$0")"

MODEL="${BRIEF_RADAR_MODEL:-qwen2.5:1.5b}"

python3 -m venv .venv
.venv/bin/pip install -r requirements.txt

export OPENMINION_HOME="$PWD"
.venv/bin/openminion setup --provider ollama --model "$MODEL" --no-chat

.venv/bin/python - <<'EOF'
import json, pathlib
p = pathlib.Path(".openminion/agents.json")
cfg = json.loads(p.read_text())
cfg["providers"]["ollama"]["timeout_seconds"] = 1200
cfg["runtime"]["chat_turn_timeout_seconds"] = 3600
cfg["runtime"]["brain_turn_timeout_seconds"] = 3600
cfg["gateway"]["api_turn_timeout_seconds"] = 3600
p.write_text(json.dumps(cfg, indent=2))
print("patched timeouts only; pipeline left at stock defaults")
EOF

cat <<'MSG'
Setup done. Before running, make sure Ollama is up and the model exists:
    ollama serve &  ollama pull qwen2.5:1.5b
Then:
    export OPENMINION_HOME="$PWD"
    export NO_PROXY=127.0.0.1,localhost no_proxy=127.0.0.1,localhost
    .venv/bin/python brief_radar.py
MSG

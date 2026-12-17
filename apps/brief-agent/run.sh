#!/usr/bin/env bash
# BriefAgent launcher.
# Loads model keys from the user's key files into the environment (never prints
# them), then runs the agent. Keys are NOT stored in this repo.
#   HCNSEC_API_KEY from ~/.hcnsec/api-key        (default profile: brief)
#   SEEK_API_KEY   from ~/.100milionseek/api-key (fallback profile: brief-seek)
#   CORTENSOR_API_KEY from env only              (profile: brief-cortensor)
set -euo pipefail
cd "$(dirname "$0")"

# httpx (used by the OpenMinion SDK) cannot parse bracketed IPv6 literals
# (e.g. [::1]) in NO_PROXY/no_proxy and fails every request with
# "InvalidURL: Invalid port: ':1]'". Strip those entries; other hosts stay
# bypassed. urllib/curl are unaffected, but the whole process benefits.
for var in NO_PROXY no_proxy; do
  val="${!var:-}"
  [ -z "$val" ] && continue
  out=""
  IFS=',' read -ra parts <<< "$val"
  for entry in "${parts[@]}"; do
    case "$entry" in *\[*) continue ;; esac
    if [ -z "$out" ]; then out="$entry"; else out="$out,$entry"; fi
  done
  export "$var=$out"
done

# OpenMinion's default per-run token budget (100k) is too tight for a
# multi-turn research run: the reasoning model adds long reasoning traces to
# the context every turn, and fetched pages accumulate. DeepSeek-V4.1-Flash
# has a large context window, so raise the budget instead of failing mid-run.
export OPENMINION_BRAIN_MAX_TOTAL_LLM_TOKENS="${OPENMINION_BRAIN_MAX_TOTAL_LLM_TOKENS:-400000}"

if [ -z "${HCNSEC_API_KEY:-}" ] && [ -f "$HOME/.hcnsec/api-key" ]; then
  HCNSEC_API_KEY="$(cat "$HOME/.hcnsec/api-key")"
  export HCNSEC_API_KEY
fi
if [ -z "${SEEK_API_KEY:-}" ] && [ -f "$HOME/.100milionseek/api-key" ]; then
  SEEK_API_KEY="$(cat "$HOME/.100milionseek/api-key")"
  export SEEK_API_KEY
fi

if [ -x "./.venv/bin/python" ]; then
  PY="./.venv/bin/python"
elif [ -x "$HOME/workspace/cortensor/.venv/bin/python" ]; then
  PY="$HOME/workspace/cortensor/.venv/bin/python"
else
  PY="python3"
fi

exec "$PY" -m brief_agent "$@"

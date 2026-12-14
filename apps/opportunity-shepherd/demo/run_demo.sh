#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
RUN_ID="${DEMO_RUN_ID:-$(date +%s)}"
SESSION="opportunity-shepherd-demo-${RUN_ID}"
STATE="demo/state-${RUN_ID}.json"
QUEUE="demo/action-queue-${RUN_ID}.jsonl"
export PYTHONPATH="$PWD/src${PYTHONPATH:+:$PYTHONPATH}"
CONFIG_ARG=()
if [[ -n "${OPENMINION_CONFIG:-}" ]]; then
  CONFIG_ARG=(--config "$OPENMINION_CONFIG")
fi
python -m opportunity_shepherd scan \
  --feed demo/feed-run-1.json \
  --state "$STATE" \
  --queue "$QUEUE" \
  --session "$SESSION" \
  --report "demo/report-run-1-${RUN_ID}.json" \
  --auto-approve ${CONFIG_ARG[@]}
python -m opportunity_shepherd scan \
  --feed demo/feed-run-2.json \
  --state "$STATE" \
  --queue "$QUEUE" \
  --session "$SESSION" \
  --report "demo/report-run-2-${RUN_ID}.json" \
  --auto-approve ${CONFIG_ARG[@]}
printf '\nstate: %s\nqueue: %s\nsession: %s\n' "$STATE" "$QUEUE" "$SESSION"

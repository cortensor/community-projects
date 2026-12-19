#!/bin/sh
# One-command demo: free-tier proxy + a real model-backed triage run.
# Usage: ./scripts/demo.sh [--limit N]
set -eu
cd "$(dirname "$0")/.."
LIMIT=1
if [ "${1:-}" = "--limit" ] && [ -n "${2:-}" ]; then LIMIT="$2"; fi

PY=".venv/bin/python"
if [ ! -x "$PY" ]; then
  echo "venv missing: python3.11 -m venv .venv && .venv/bin/pip install -e ."
  exit 1
fi

mkdir -p var artifacts
rm -f var/provider-calls.jsonl var/requests/*.json 2>/dev/null || true
mkdir -p var/requests

echo "== starting the rate-limit proxy (free tier: one reply / 45 s) =="
"$PY" -u tools/pollinations_proxy.py --port 8765 \
  --log var/provider-calls.jsonl --dump-dir var/requests > var/proxy.log 2>&1 &
PROXY_PID=$!
trap 'kill $PROXY_PID 2>/dev/null || true' EXIT INT TERM

i=0
while [ $i -lt 20 ]; do
  if "$PY" - <<'EOF' >/dev/null 2>&1
import urllib.request
urllib.request.urlopen("http://127.0.0.1:8765/health", timeout=2)
EOF
  then break; fi
  sleep 1; i=$((i+1))
done

echo "== triaging $LIMIT real issues from examples/snapshot.json =="
PYTHONPATH=src "$PY" -u -m issue_radar.cli \
  --config config/agents.json --db var/demo.db --out artifacts \
  triage --snapshot examples/snapshot.json --limit "$LIMIT"

echo
echo "== memory after the run =="
PYTHONPATH=src "$PY" -m issue_radar.cli --db var/demo.db status | head -12
echo
echo "artifacts: $(ls artifacts | tail -2 | tr '\n' ' ')"
